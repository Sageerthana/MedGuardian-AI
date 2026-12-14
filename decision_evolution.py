"""Isolated synthetic decision lifecycle; no changes to baseline patient records.
Local index contains artifact references, not the decision or clinical payloads.
Single-user demonstration, not a concurrent or authenticated clinical service.
"""
import base64
import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from config import DATAPACKS, AGENT_IDS
from context_engine import create_agent_conversation
from security_gateway import SecurityGateway, write_audit
from memory_engine import call_meko, record_decision
from agents.pharmacy_agent import detect_conflicts
from agents.utils import as_list, is_missing

INDEX = Path(__file__).resolve().parent / 'evaluation' / 'decision_evolution_index.json'
PATIENT = 'P010'
TYPE = 'EVIDENCE_AWARE_REVIEW'
RULE_VERSION = 'demo-rules-1'
SCENARIOS = {
    'Additional reported allergy': 'clinical_allergies',
    'HbA1c result becomes unavailable': 'hba1c',
    'Administrative note correction': 'administrative_note',
}
DEPENDENCIES = {
    'Medication review': ('clinical_allergies', 'pharmacy_allergies', 'medications'),
    'Lab completeness': ('hba1c',),
}
REVIEW_OPTIONS = ('Request further verification', 'Acknowledge findings; no treatment authorization')


def now():
    return datetime.now(timezone.utc).isoformat()


def raw_bytes(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load_index():
    if not INDEX.exists():
        return {}
    result = json.loads(INDEX.read_text(encoding='utf-8'))
    if not isinstance(result, dict):
        raise ValueError('Invalid evolution index')
    return result


def save_case(case, expected=None):
    cases = load_index()
    key = case['case_id']
    if cases.get(key) != expected:
        raise RuntimeError('Case changed; reload before writing')
    cases[key] = case
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    temp = INDEX.with_suffix('.tmp')
    temp.write_text(json.dumps(cases, indent=2), encoding='utf-8')
    temp.replace(INDEX)


def snapshot_rules(fields):
    allergies = sorted(set(as_list(fields['clinical_allergies']) + as_list(fields['pharmacy_allergies'])))
    medications = as_list(fields['medications'])
    conflicts = detect_conflicts(medications, allergies)
    med_missing = any(is_missing(fields[k]) or fields[k] == [] for k in DEPENDENCIES['Medication review'])
    med_status = 'REVIEW_REQUIRED' if conflicts else ('INCOMPLETE_CONTEXT' if med_missing else 'NO_RULE_FLAGS')
    return {'Medication review': {'status': med_status, 'findings': [c['message'] for c in conflicts]},
            'Lab completeness': {'status': 'MISSING_INFORMATION' if is_missing(fields['hba1c']) else 'DOCUMENTED', 'findings': []}}


def changed_fields(before, after):
    def normalize(key, value):
        if key in ('clinical_allergies', 'pharmacy_allergies', 'medications'):
            return sorted(set(str(v).strip().casefold() for v in as_list(value)))
        return value
    return [key for key in before if normalize(key, before[key]) != normalize(key, after[key])]


def assess(previous, current):
    changes = changed_fields(previous['fields'], current['fields'])
    return {rule: {'status': 'REVALIDATION_REQUIRED' if set(fields)&set(changes) else 'DEPENDENCIES_UNCHANGED',
                   'changed_dependencies': [f for f in fields if f in changes]}
            for rule, fields in DEPENDENCIES.items()}


def apply_scenario(fields, scenario):
    updated = deepcopy(fields)
    if scenario == 'Additional reported allergy':
        if 'sulfonamides' in [x.casefold() for x in as_list(updated['clinical_allergies'])]:
            raise ValueError('This scenario was already applied')
        updated['clinical_allergies'] = as_list(updated['clinical_allergies']) + ['Sulfonamides']
    elif scenario == 'HbA1c result becomes unavailable':
        updated['hba1c'] = None
    elif scenario == 'Administrative note correction':
        updated['administrative_note'] = 'Corrected synthetic administrative note'
    else:
        raise ValueError('Unknown scenario')
    if not changed_fields(fields, updated):
        raise ValueError('No new evidence change')
    return updated


async def conversation(gateway):
    return await create_agent_conversation(gateway, 'care_plan', 'clinical')


async def tool(gateway, name, cid, **kwargs):
    return await call_meko(gateway, name, dict(kwargs, conversation_id=cid,
                           datapack_id=DATAPACKS['clinical'], agent_id=AGENT_IDS['care_plan']))


async def store(gateway, cid, payload):
    raw = raw_bytes(payload)
    if len(raw) >= 1_000_000:
        raise ValueError('Artifact too large')
    filename = f"evolution_{payload['case_id']}_{payload['kind']}_{payload['version']}.json"
    response = await tool(gateway, 'artifact_put', cid, filename=filename,
                          content_base64=base64.b64encode(raw).decode('ascii'), content_type='application/json')
    if not isinstance(response, dict) or response.get('content_hash') != digest(raw) or not response.get('artifact_id'):
        raise ValueError('Artifact upload not verified')
    return {'content_hash': digest(raw), 'artifact_id': response['artifact_id'], 'size_bytes': len(raw),
            'filename': filename, 'version': payload['version'], 'kind': payload['kind'], 'conversation_id': cid}


async def fetch(gateway, cid, case_id, ref):
    if not re.fullmatch('[0-9a-f]{64}', ref['content_hash']):
        raise ValueError('Invalid reference')
    response = await tool(gateway, 'artifact_get', cid, content_hash=ref['content_hash'])
    raw = base64.b64decode(response['content_base64'], validate=True)
    if len(raw) != ref['size_bytes'] or digest(raw) != ref['content_hash']:
        raise ValueError('Evolution artifact integrity mismatch')
    data = json.loads(raw)
    if (data.get('case_id') != case_id or data.get('patient_id') != PATIENT or data.get('synthetic') is not True
        or data.get('kind') != ref['kind'] or data.get('version') != ref['version']
        or data.get('schema_version') != 1):
        raise ValueError('Evolution artifact identity mismatch')
    write_audit('care_plan', 'clinical', 'artifact_get', 'VERIFIED', 'Evolution artifact hash and identity verified')
    return data


def envelope(case_id, kind, version, **fields):
    return dict(fields, case_id=case_id, kind=kind, version=version, patient_id=PATIENT,
                synthetic=True, schema_version=1, timestamp=now())


async def start_case(session):
    # Only actual live verified artifacts are used for initial evidence.
    clinical = await SecurityGateway(session,'clinical').retrieve_patient_artifact(PATIENT,'clinical')
    pharmacy = await SecurityGateway(session,'pharmacy').retrieve_patient_artifact(PATIENT,'pharmacy')
    if any(x['status'] != 'VERIFIED_ARTIFACT' for x in (clinical,pharmacy)):
        raise ValueError('Baseline evidence unavailable')
    c, p = clinical['record'], pharmacy['record']
    fields = dict(clinical_allergies=c['allergies'], pharmacy_allergies=p['allergies'], medications=p['medications'],
                  hba1c=c['lab_results']['HbA1c_percent'], administrative_note='Original synthetic administrative note')
    case_id = uuid4().hex
    gateway = SecurityGateway(session,'care_plan')
    cid = await conversation(gateway)
    payload = envelope(case_id,'snapshot',1,fields=fields,scenario='Live baseline projection',
                       source_artifacts=[clinical['source'],pharmacy['source']],parent_hash=None)
    ref = await store(gateway,cid,payload)
    case = dict(case_id=case_id,patient_id=PATIENT,created_at=now(),snapshots=[ref],reviews=[])
    save_case(case)
    return case_id


async def load_case(session, case_id):
    case = load_index()[case_id]
    if case.get('case_id') != case_id or case.get('patient_id') != PATIENT:
        raise ValueError('Invalid case index')
    gateway = SecurityGateway(session,'care_plan')
    cid = await conversation(gateway)
    snapshots, reviews = [], []
    for i, ref in enumerate(case['snapshots'],1):
        item = await fetch(gateway,cid,case_id,ref)
        if ref['kind'] != 'snapshot' or item['version'] != i or item['parent_hash'] != (case['snapshots'][i-2]['content_hash'] if i>1 else None):
            raise ValueError('Broken snapshot chain')
        snapshots.append(item)
    previous_version = 0
    for ref in case['reviews']:
        item = await fetch(gateway,cid,case_id,ref)
        v = item['version']
        if (ref['kind'] != 'review' or not previous_version < v <= len(snapshots)
            or item['snapshot_hash'] != case['snapshots'][v-1]['content_hash']
            or item['parent_review_hash'] != (case['reviews'][len(reviews)-1]['content_hash'] if reviews else None)
            or item['rule_version'] != RULE_VERSION
            or item['findings'] != snapshot_rules(snapshots[v-1]['fields'])):
            raise ValueError('Broken decision chain')
        previous_version = v
        reviews.append(item)
    return {'index':case,'snapshots':snapshots,'reviews':reviews}


async def add_update(session,case_id,scenario):
    view = await load_case(session,case_id)
    case = view['index']
    if not view['reviews'] or view['reviews'][-1]['version'] != len(view['snapshots']):
        raise ValueError('Save current simulated review first')
    previous = view['snapshots'][-1]
    updated = apply_scenario(previous['fields'],scenario)
    new = deepcopy(case)
    gateway = SecurityGateway(session,'care_plan')
    cid = await conversation(gateway)
    payload = envelope(case_id,'snapshot',previous['version']+1,fields=updated,scenario=scenario,
                       source_artifacts=previous['source_artifacts'],parent_hash=case['snapshots'][-1]['content_hash'])
    new['snapshots'].append(await store(gateway,cid,payload))
    save_case(new,case)
    return case_id


async def save_review(session,case_id,choice):
    if choice not in REVIEW_OPTIONS:
        raise ValueError('Choose a permitted simulated review')
    view = await load_case(session,case_id)
    case = view['index']
    snap = view['snapshots'][-1]
    if view['reviews'] and view['reviews'][-1]['version'] == snap['version']:
        raise ValueError('Version already reviewed')
    previous_review = view['reviews'][-1] if view['reviews'] else None
    affected = assess(view['snapshots'][previous_review['version']-1],snap) if previous_review else {}
    payload = envelope(case_id,'review',snap['version'],decision_id=uuid4().hex,
                       snapshot_hash=case['snapshots'][-1]['content_hash'],
                       parent_review_hash=case['reviews'][-1]['content_hash'] if case['reviews'] else None,
                       findings=snapshot_rules(snap['fields']),dependencies=DEPENDENCIES_JSON,
                       revalidation=affected,review=choice,rule_version=RULE_VERSION,
                       disclaimer='Simulated reviewer only; no treatment or prescription changes authorized.')
    gateway = SecurityGateway(session,'care_plan')
    cid = await conversation(gateway)
    ref = await store(gateway,cid,payload)
    ref.update(decision_id=payload['decision_id'],memory_status='NOT_ATTEMPTED',trace_status='NOT_ATTEMPTED')
    new = deepcopy(case); new['reviews'].append(ref)
    save_case(new,case)
    # Persist reference before auxiliary writes, so a partial failure never loses the review.
    completed = deepcopy(new); outcome = completed['reviews'][-1]
    try:
        memory = await tool(gateway,'memory_add',cid,text=(f'Synthetic patient {PATIENT}. Evidence-aware review {payload["decision_id"]}. '
            f'Case {case_id}. Version {snap["version"]}. {choice}. No treatment authorized.'),
            metadata=json.dumps(dict(patient_id=PATIENT,synthetic=True,decision_type=TYPE,case_id=case_id,
                                     decision_id=payload['decision_id'],artifact={'content_hash':ref['content_hash']})))
        outcome['memory_status'] = 'WRITE_RETURNED' if memory is not None else 'UNCONFIRMED'
    except Exception as error:
        outcome['memory_status'] = 'UNCONFIRMED_'+type(error).__name__
    save_case(completed,new)
    traced = deepcopy(completed)
    try:
        result = await record_decision(gateway,cid,PATIENT,'Save synthetic evidence-aware review',
                    {'case_id':case_id,'decision_id':payload['decision_id'],'version':snap['version'],
                     'snapshot_hash':payload['snapshot_hash'],'review_hash':ref['content_hash'],'revalidation':affected},
                    'Compare explicit rule dependencies across verified context versions; preserve prior evidence.')
        traced['reviews'][-1]['trace_status'] = 'ACCEPTED' if isinstance(result,dict) and result.get('status')=='accepted' else 'UNCONFIRMED'
    except Exception as error:
        traced['reviews'][-1]['trace_status'] = 'UNCONFIRMED_'+type(error).__name__
    save_case(traced,completed)
    return case_id


DEPENDENCIES_JSON = {k:list(v) for k,v in DEPENDENCIES.items()}


async def handoff(session,case_id,recipient):
    # Explicit minimum-disclosure projection; role selection is a demo, not authentication.
    if recipient != 'clinical':
        write_audit(recipient,'clinical','decision_handoff','DENIED','Only clinical role may receive this projection')
        raise PermissionError('Handoff blocked by application policy')
    view = await load_case(session,case_id)
    if not view['reviews']:
        raise ValueError('No saved review')
    review, ref = view['reviews'][-1],view['index']['reviews'][-1]
    gateway = SecurityGateway(session,'care_plan')
    cid = await conversation(gateway)
    result = await tool(gateway,'memory_search',cid,query=f'Evidence-aware review {review["decision_id"]} synthetic patient {PATIENT} case {case_id}',limit=20)
    hits = []
    for item in result.get('results',[]):
        m = item.get('metadata') or {}
        if (isinstance(m,dict) and m.get('patient_id')==PATIENT and m.get('synthetic') is True
            and m.get('decision_type')==TYPE and m.get('case_id')==case_id and m.get('decision_id')==review['decision_id']
            and m.get('meko_datapack_id')==DATAPACKS['clinical'] and item.get('agent_id')==AGENT_IDS['care_plan']
            and (m.get('artifact') or {}).get('content_hash')==ref['content_hash']):
            hits.append(item)
    # The underlying review was already fetched by hash and verified by load_case.
    if not hits:
        return {'status':'MEMORY_NOT_VERIFIED','message':'Stored review artifact verified; exact matching memory not returned. No handoff released.'}
    receiver = SecurityGateway(session,'clinical')
    receiver_cid = await create_agent_conversation(receiver,'clinical','clinical')
    write_audit('clinical','clinical','decision_handoff','VERIFIED','Minimum-disclosure projection from verified care-plan memory')
    projection = {'status':'VERIFIED_HANDOFF','patient_id':PATIENT,'reviewed_version':review['version'],
            'current_version':len(view['snapshots']), 'review_state':'REVALIDATION_PENDING' if review['version']!=len(view['snapshots']) else 'SIMULATED_REVIEW_RECORDED',
            'lab_documentation':review['findings']['Lab completeness']['status'], 'reviewer_action':review['review'],
            'receiver_conversation':receiver_cid,'memory_matches':len(hits)}
    try:
        trace = await record_decision(gateway,cid,PATIENT,'Release authorized clinical handoff',projection,
                                      'Exact care-plan memory matched verified review artifact; release only allowlisted fields.')
        projection['handoff_trace'] = 'ACCEPTED' if isinstance(trace,dict) and trace.get('status')=='accepted' else 'UNCONFIRMED'
    except Exception as exc:
        projection['handoff_trace'] = 'UNCONFIRMED_'+type(exc).__name__
    return projection
