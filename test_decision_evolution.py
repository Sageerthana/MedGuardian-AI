"""Offline tests. No live Meko calls, no original dataset writes."""
import asyncio
import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import decision_evolution as de
import structured_context as sc
import security_gateway as sg
from config import DATAPACKS


class Result:
    def __init__(self,data): self.data=data
    def model_dump(self,**kwargs): return {'isError':False,'structuredContent':{'result':json.dumps(self.data)}}


class Backend:
    def __init__(self):
        self.calls=[]; self.objects={}; self.memories=[]; self.fail_memory=False
    async def call_tool(self,name,arguments=None):
        a=dict(arguments or {}); self.calls.append((name,a)); d=a['datapack_id']
        if name=='conversation_create': return Result({'id':f'c-{len(self.calls)}'})
        if name=='artifact_put':
            raw=base64.b64decode(a['content_base64']); h=hashlib.sha256(raw).hexdigest(); self.objects[d,h]=raw
            return Result({'content_hash':h,'artifact_id':h[:24]})
        if name=='artifact_get': return Result({'content_base64':base64.b64encode(self.objects[d,a['content_hash']]).decode()})
        if name=='memory_add':
            if self.fail_memory: raise RuntimeError('mock failure')
            m=json.loads(a['metadata']); m['meko_datapack_id']=d
            self.memories.append({'id':str(len(self.memories)), 'metadata':m,'agent_id':a['agent_id'],'memory':a['text']})
            return Result({'status':'accepted'})
        if name=='memory_search': return Result({'results':self.memories})
        if name=='conversation_add_message': return Result({'status':'accepted'})
        raise AssertionError(name)


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); root=Path(temp.name)
        for module,key,path in [(de,'INDEX',root/'index.json'),(sc,'REGISTRY_FILE',root/'registry.json'),(sc,'FULL_REGISTRY_FILE',root/'full.json'),(sg,'AUDIT_FILE',root/'audit.jsonl')]:
            p=patch.object(module,key,path); p.start(); self.addCleanup(p.stop)
        self.backend=Backend(); entries=[]
        records={'clinical':{'age':26,'sex':'Female','blood_group':'O+','medical_history':['Asthma'],'allergies':['Penicillin'],'lab_results':{'hemoglobin_g_dl':15.8,'HbA1c_percent':9.2}},'pharmacy':{'medications':['Amoxicillin'],'allergies':['Penicillin'],'prescription_status':'Pending review'}}
        for cat,record in records.items():
            record.update(patient_id='P010',record_id=sc.PREFIXES[cat]+'010',synthetic=True)
            payload=dict(schema_version=1,project='MedGuardian AI',category=cat,patient_id='P010',synthetic=True,record=record)
            raw=de.raw_bytes(payload); h=de.digest(raw); self.backend.objects[DATAPACKS[cat],h]=raw
            entries.append(dict(patient_id='P010',category=cat,datapack_id=DATAPACKS[cat],record_id=record['record_id'],content_hash=h,artifact_id=h[:24],size_bytes=len(raw),filename=cat+'_P010.json'))
        sc.REGISTRY_FILE.write_text(json.dumps(entries)); self.original=sc.REGISTRY_FILE.read_bytes()
    async def setup_review(self):
        case=await de.start_case(self.backend); await de.save_review(self.backend,case,de.REVIEW_OPTIONS[0]); return case
    async def test_baseline_live_projection_and_immutable_registry(self):
        case=await self.setup_review(); view=await de.load_case(self.backend,case)
        self.assertEqual(view['reviews'][0]['findings']['Medication review']['status'],'REVIEW_REQUIRED')
        self.assertEqual(sc.REGISTRY_FILE.read_bytes(),self.original)
        self.assertNotIn('fields',de.load_index()[case]['snapshots'][0])
    async def test_allergy_change_targets_only_medication_review(self):
        case=await self.setup_review(); await de.add_update(self.backend,case,'Additional reported allergy'); v=await de.load_case(self.backend,case)
        a=de.assess(*v['snapshots']); self.assertEqual(a['Medication review']['status'],'REVALIDATION_REQUIRED'); self.assertEqual(a['Lab completeness']['status'],'DEPENDENCIES_UNCHANGED')
        self.assertEqual(de.snapshot_rules(v['snapshots'][-1]['fields'])['Medication review']['status'],'REVIEW_REQUIRED')
    async def test_lab_change_targets_only_lab_review(self):
        case=await self.setup_review(); await de.add_update(self.backend,case,'HbA1c result becomes unavailable'); v=await de.load_case(self.backend,case)
        a=de.assess(*v['snapshots']); self.assertEqual(a['Lab completeness']['status'],'REVALIDATION_REQUIRED'); self.assertEqual(a['Medication review']['status'],'DEPENDENCIES_UNCHANGED'); self.assertEqual(de.snapshot_rules(v['snapshots'][-1]['fields'])['Lab completeness']['status'],'MISSING_INFORMATION')
    async def test_unrelated_change_does_not_invalidate_rules(self):
        case=await self.setup_review(); await de.add_update(self.backend,case,'Administrative note correction'); v=await de.load_case(self.backend,case)
        self.assertNotEqual(v['index']['snapshots'][0]['content_hash'],v['index']['snapshots'][1]['content_hash']); self.assertTrue(all(x['status']=='DEPENDENCIES_UNCHANGED' for x in de.assess(*v['snapshots']).values()))
    async def test_revision_preserves_prior_artifact(self):
        case=await self.setup_review(); original=de.load_index()[case]['reviews'][0]; await de.add_update(self.backend,case,'HbA1c result becomes unavailable'); await de.save_review(self.backend,case,de.REVIEW_OPTIONS[1]); v=await de.load_case(self.backend,case)
        self.assertEqual(v['index']['reviews'][0],original); self.assertEqual(v['reviews'][1]['parent_review_hash'],original['content_hash']); self.assertEqual(v['reviews'][1]['revalidation']['Lab completeness']['status'],'REVALIDATION_REQUIRED')
    async def test_billing_denied_without_calls(self):
        case=await self.setup_review(); count=len(self.backend.calls)
        with self.assertRaises(PermissionError): await de.handoff(self.backend,case,'billing')
        self.assertEqual(len(self.backend.calls),count)
    async def test_clinical_handoff_minimum_projection(self):
        case=await self.setup_review(); r=await de.handoff(self.backend,case,'clinical'); self.assertEqual(r['status'],'VERIFIED_HANDOFF'); self.assertEqual(r['handoff_trace'],'ACCEPTED'); self.assertNotIn('Amoxicillin',json.dumps(r)); self.assertNotIn('Penicillin',json.dumps(r))
    async def test_unrelated_memory_no_handoff(self):
        case=await self.setup_review(); self.backend.memories[0]['metadata']['patient_id']='P999'; r=await de.handoff(self.backend,case,'clinical'); self.assertEqual(r['status'],'MEMORY_NOT_VERIFIED')
    async def test_tampered_artifact_fails_closed(self):
        case=await self.setup_review(); ref=de.load_index()[case]['snapshots'][0]; self.backend.objects[DATAPACKS['clinical'],ref['content_hash']]+=b' '
        with self.assertRaises(ValueError): await de.load_case(self.backend,case)
    async def test_partial_memory_failure_preserves_review(self):
        self.backend.fail_memory=True; case=await self.setup_review(); v=await de.load_case(self.backend,case); self.assertEqual(len(v['reviews']),1); self.assertTrue(v['index']['reviews'][0]['memory_status'].startswith('UNCONFIRMED')); self.assertEqual((await de.handoff(self.backend,case,'clinical'))['status'],'MEMORY_NOT_VERIFIED')
    async def test_duplicate_review_and_unreviewed_update_blocked(self):
        case=await de.start_case(self.backend)
        with self.assertRaises(ValueError): await de.add_update(self.backend,case,'Administrative note correction')
        await de.save_review(self.backend,case,de.REVIEW_OPTIONS[0])
        with self.assertRaises(ValueError): await de.save_review(self.backend,case,de.REVIEW_OPTIONS[0])

if __name__=='__main__': unittest.main(verbosity=2)
