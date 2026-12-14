"""Offline integration tests using a simulated Meko backend; no network or real data."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import structured_context as sc
import security_gateway as sg
from artifact_pilot import serialize
from config import DATAPACKS, AGENT_IDS
from context_engine import get_patient_context
from evaluate_system import evaluate_patient, has_sources
from orchestrator import clinical_workflow, billing_workflow


class Result:
    def __init__(self, data):
        self.data = data

    def model_dump(self, **kwargs):
        return {"isError": False, "structuredContent": {"result": json.dumps(self.data)}}


class MockMeko:
    def __init__(self):
        self.calls = []
        self.objects = {}
        self.memories = []

    async def call_tool(self, tool, arguments=None):
        a = dict(arguments or {})
        self.calls.append((tool, a))
        if tool == 'conversation_create':
            return Result({'id': f'conversation-{len(self.calls)}'})
        if tool == 'artifact_get':
            raw = self.objects[a['datapack_id'], a['content_hash']]
            return Result({'content_base64': base64.b64encode(raw).decode('ascii')})
        if tool == 'memory_search':
            return Result({'results': self.memories})
        raise AssertionError(f'Unexpected mock tool: {tool}')


class TestIntegration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        for p in (patch.object(sc, 'REGISTRY_FILE', base/'pilot.json'),
                  patch.object(sc, 'FULL_REGISTRY_FILE', base/'full.json'),
                  patch.object(sg, 'AUDIT_FILE', base/'audit.jsonl'),
                  patch.dict(os.environ, {'MEDGUARDIAN_RETRIEVAL': 'artifact'})):
            p.start()
            self.addCleanup(p.stop)
        self.backend = MockMeko()
        self.pid = 'P016'
        self.records = {
            'clinical': dict(age=40, sex='Female', blood_group='A+', medical_history=['Asthma'],
                             allergies=['Penicillin'], lab_results={'hemoglobin_g_dl': 13.2, 'HbA1c_percent': None}),
            'pharmacy': dict(medications=['Amoxicillin'], allergies=['Penicillin'], prescription_status='Pending review'),
            'billing': dict(invoice_amount_inr=1234, insurance_status='Insured', payment_status='Paid')
        }
        self.entries = []
        for category, record in self.records.items():
            record.update(patient_id=self.pid, record_id=sc.PREFIXES[category]+'016', synthetic=True)
            self.add_entry(category, record)
        self.save_registry()

    def add_entry(self, category, record):
        raw = serialize({'schema_version': 1, 'project': 'MedGuardian AI', 'category': category,
                         'patient_id': self.pid, 'synthetic': True, 'record': record})
        digest = hashlib.sha256(raw).hexdigest()
        self.backend.objects[DATAPACKS[category], digest] = raw
        self.entries.append(dict(patient_id=self.pid, category=category, datapack_id=DATAPACKS[category],
                                 record_id=sc.PREFIXES[category]+'016', artifact_id='artifact-'+category,
                                 filename=category+'_P016.json', size_bytes=len(raw), content_hash=digest))

    def save_registry(self):
        sc.REGISTRY_FILE.write_text(json.dumps(self.entries), encoding='utf-8')

    async def test_full_workflow_19_checks(self):
        result = await evaluate_patient(self.backend, self.pid, self.records['clinical'], self.records['pharmacy'],
                                        self.records['billing'], {'potential_allergy_conflict': True, 'missing_HbA1c': True})
        self.assertEqual(result['status'], 'PASS', result['failed_checks'])
        self.assertEqual(len(result['checks']), 19)
        self.assertEqual(result['retrieval_mode'], 'artifact')
        self.assertEqual(result['memory_status'], 'NO_VERIFIED_HISTORY')
        self.assertEqual(sum(t == 'artifact_get' for t, a in self.backend.calls), 3)
        self.assertFalse(any(t == 'knowledgebase_search' for t, a in self.backend.calls))

    async def test_memory_recall_unchanged(self):
        raw = serialize({'patient_id': self.pid, 'decision_id': 'decision-1', 'synthetic': True,
                         'decision_type': 'SIMULATED_REVIEW', 'decision': 'Simulated review', 'timestamp': '2026-12-08'})
        digest = hashlib.sha256(raw).hexdigest()
        self.backend.objects[DATAPACKS['clinical'], digest] = raw
        self.backend.memories = [{'id': 'memory-1', 'agent_id': AGENT_IDS['care_plan'],
                                 'memory': 'Synthetic patient P016. Simulated review.', 'metadata': {
                                     'patient_id': self.pid, 'decision_id': 'decision-1', 'synthetic': True,
                                     'decision_type': 'SIMULATED_REVIEW', 'meko_datapack_id': DATAPACKS['clinical'],
                                     'artifact': {'content_hash': digest}}}]
        result = await clinical_workflow(self.backend, self.pid)
        self.assertEqual(result['historical_memory']['status'], 'VERIFIED_HISTORY_FOUND')
        self.assertEqual(result['historical_memory']['verified_decisions'], 1)
        self.assertTrue(result['care_plan']['medication_conflicts'])

    async def test_billing_only_output(self):
        report = await billing_workflow(self.backend, self.pid)
        self.assertEqual(report['billing_report']['billing_summary']['invoice_amount_inr'], 1234)
        self.assertNotIn('clinical_report', report)
        self.assertNotIn('historical_memory', report)
        self.assertTrue(all(a['datapack_id'] == DATAPACKS['billing'] for _, a in self.backend.calls))

    async def test_role_denials_no_backend(self):
        for role, category in [('billing', 'clinical'), ('billing', 'pharmacy'), ('clinical', 'billing'), ('pharmacy', 'clinical')]:
            with self.subTest(role=role, category=category):
                with self.assertRaises(PermissionError):
                    await sg.SecurityGateway(self.backend, role).retrieve_patient_artifact(self.pid, category)
        self.assertEqual(self.backend.calls, [])

    async def test_generic_artifact_get_still_denied(self):
        with self.assertRaises(PermissionError):
            await sg.SecurityGateway(self.backend, 'billing').call_tool('artifact_get', {
                'datapack_id': DATAPACKS['billing'], 'content_hash': self.entries[0]['content_hash']})
        self.assertEqual(self.backend.calls, [])

    async def test_role_impersonation_denied(self):
        result = await get_patient_context(sg.SecurityGateway(self.backend, 'billing'), 'clinical', 'clinical', self.pid)
        self.assertEqual(result['status'], 'ACCESS_DENIED')
        self.assertEqual(self.backend.calls, [])

    async def test_unknown_patient_no_fallback(self):
        result = await get_patient_context(sg.SecurityGateway(self.backend, 'clinical'), 'clinical', 'clinical', 'P999')
        self.assertEqual(result['status'], 'NO_VERIFIED_RECORD')
        self.assertEqual(self.backend.calls, [])

    async def test_corrupt_bytes_fail_closed(self):
        entry = self.entries[0]
        key = (entry['datapack_id'], entry['content_hash'])
        self.backend.objects[key] += b' '
        with self.assertRaises(ValueError):
            await get_patient_context(sg.SecurityGateway(self.backend, 'clinical'), 'clinical', 'clinical', self.pid)
        self.assertFalse(any(t == 'knowledgebase_search' for t, a in self.backend.calls))

    async def test_wrong_identity_even_valid_hash(self):
        self.entries.pop(0)
        self.add_entry('clinical', dict(self.records['clinical'], patient_id='P077'))
        self.save_registry()
        with self.assertRaises(ValueError):
            await sg.SecurityGateway(self.backend, 'clinical').retrieve_patient_artifact(self.pid, 'clinical')

    async def test_registry_scope_mismatch(self):
        self.entries[0]['datapack_id'] = DATAPACKS['billing']
        self.save_registry()
        with self.assertRaises(ValueError):
            await sg.SecurityGateway(self.backend, 'clinical').retrieve_patient_artifact(self.pid, 'clinical')
        self.assertEqual(self.backend.calls, [])

    async def test_duplicate_registry_entries(self):
        self.entries.append(dict(self.entries[0]))
        self.save_registry()
        with self.assertRaises(ValueError):
            await sg.SecurityGateway(self.backend, 'clinical').retrieve_patient_artifact(self.pid, 'clinical')
        self.assertEqual(self.backend.calls, [])

    async def test_provenance_not_fake_chunk_ids(self):
        billing = (await billing_workflow(self.backend, self.pid))['billing_report']
        self.assertTrue(has_sources(billing, self.pid, 'billing'))
        self.assertNotIn('chunk_id', billing['sources'][0])
        billing['sources'][0]['patient_id'] = 'P077'
        self.assertFalse(has_sources(billing, self.pid, 'billing'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
