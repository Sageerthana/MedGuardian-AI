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


REGISTRY_KEY = 'medguardian-decision-evolution-registry-v1'
REGISTRY_RECORD_TYPE = 'MEDGUARDIAN_EVOLUTION_REGISTRY'
REGISTRY_QUERY = 'MedGuardian decision evolution registry medguardian-decision-evolution-registry-v1'


def validate_index(result):
    """Validate a registry before trusting or migrating its artifact references."""
    if not isinstance(result, dict):
        raise ValueError('Invalid evolution index: expected an object')
    for key, case in result.items():
        if not isinstance(case, dict) or key != case.get('case_id'):
            raise ValueError('Invalid evolution index: case identity mismatch')
        if case.get('patient_id') != PATIENT:
            raise ValueError('Invalid evolution index: unexpected patient')
        if not isinstance(case.get('created_at'), str):
            raise ValueError('Invalid evolution index: missing creation time')
        snapshots = case.get('snapshots')
        reviews = case.get('reviews')
        if not isinstance(snapshots, list) or not snapshots:
            raise ValueError('Invalid evolution index: missing snapshots')
        if not isinstance(reviews, list):
            raise ValueError('Invalid evolution index: invalid reviews')
        for expected_version, ref in enumerate(snapshots, 1):
            _validate_ref(ref, 'snapshot', expected_version)
        seen_review_versions = set()
        previous = 0
        for ref in reviews:
            version = ref.get('version') if isinstance(ref, dict) else None
            if not isinstance(version, int) or not previous < version <= len(snapshots):
                raise ValueError('Invalid evolution index: review version sequence')
            if version in seen_review_versions:
                raise ValueError('Invalid evolution index: duplicate review version')
            _validate_ref(ref, 'review', version)
            if not ref.get('decision_id'):
                raise ValueError('Invalid evolution index: missing decision reference')
            seen_review_versions.add(version)
            previous = version
    return deepcopy(result)


def _validate_ref(ref, kind, version):
    if not isinstance(ref, dict):
        raise ValueError('Invalid evolution artifact reference')
    if ref.get('kind') != kind or ref.get('version') != version:
        raise ValueError('Invalid evolution artifact reference sequence')
    if not isinstance(ref.get('content_hash'), str) or not re.fullmatch(r'[0-9a-f]{64}', ref['content_hash']):
        raise ValueError('Invalid evolution artifact hash')
    if not isinstance(ref.get('artifact_id'), str) or not ref['artifact_id']:
        raise ValueError('Invalid evolution artifact ID')
    if not isinstance(ref.get('size_bytes'), int) or ref['size_bytes'] <= 0:
        raise ValueError('Invalid evolution artifact size')
    if not isinstance(ref.get('filename'), str) or not ref['filename'].endswith('.json'):
        raise ValueError('Invalid evolution artifact filename')
    if not isinstance(ref.get('conversation_id'), str) or not ref['conversation_id']:
        raise ValueError('Invalid evolution artifact conversation')


def load_local_index(path=None):
    """Read the private local index only for the one-time migration utility."""
    source = Path(path) if path else INDEX
    if not source.exists():
        raise FileNotFoundError(f'Local Decision Evolution index not found: {source}')
    return validate_index(json.loads(source.read_text(encoding='utf-8')))


def _metadata_dict(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


async def _registry_pointers(gateway, cid):
    response = await tool(gateway, 'memory_search', cid, query=REGISTRY_QUERY, limit=100)
    results = response.get('results', []) if isinstance(response, dict) else []
    pointers = []
    for item in results:
        if not isinstance(item, dict):
            continue
        metadata = _metadata_dict(item.get('metadata'))
        agent_id = item.get('agent_id') or metadata.get('agent_id')
        artifact = metadata.get('artifact') or {}
        if not isinstance(artifact, dict):
            continue
        if (metadata.get('record_type') != REGISTRY_RECORD_TYPE
            or metadata.get('registry_key') != REGISTRY_KEY):
            continue
        if (metadata.get('synthetic') is not True
            or metadata.get('patient_id') != PATIENT
            or metadata.get('meko_datapack_id') != DATAPACKS['clinical']
            or agent_id != AGENT_IDS['care_plan']):
            raise ValueError('Persistent registry pointer failed role, patient or datapack validation')
        version = metadata.get('registry_version')
        if isinstance(version, str) and version.isdigit():
            version = int(version)
        if not isinstance(version, int) or version < 1:
            raise ValueError('Persistent registry pointer has an invalid version')
        if not re.fullmatch(r'[0-9a-f]{64}', str(artifact.get('content_hash', ''))):
            raise ValueError('Persistent registry pointer has an invalid artifact hash')
        if not isinstance(artifact.get('size_bytes'), int) or artifact['size_bytes'] <= 0:
            raise ValueError('Persistent registry pointer has an invalid artifact size')
        pointers.append({
            'registry_version': version,
            'artifact': artifact,
            'created_at': item.get('created_at') or metadata.get('timestamp') or ''
        })
    pointers.sort(key=lambda x: (x['registry_version'], x['created_at']), reverse=True)
    return pointers


async def load_registry_state(session):
    """Load the newest registry pointer from Meko and verify the referenced artifact."""
    gateway = SecurityGateway(session, 'care_plan')
    cid = await conversation(gateway)
    pointers = await _registry_pointers(gateway, cid)
    if not pointers:
        return None

    pointer = pointers[0]
    ref = pointer['artifact']
    response = await tool(gateway, 'artifact_get', cid, content_hash=ref['content_hash'])
    encoded = response.get('content_base64') if isinstance(response, dict) else None
    if not encoded:
        raise ValueError('Persistent case registry artifact is unavailable')
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) != ref['size_bytes'] or digest(raw) != ref['content_hash']:
        raise ValueError('Persistent case registry integrity check failed')
    payload = json.loads(raw.decode('utf-8'))
    if (payload.get('schema_version') != 1
        or payload.get('registry_key') != REGISTRY_KEY
        or payload.get('registry_version') != pointer['registry_version']):
        raise ValueError('Persistent case registry identity mismatch')
    cases = validate_index(payload.get('cases'))
    write_audit('care_plan', 'clinical', 'evolution_registry_get', 'VERIFIED',
                'Persistent registry artifact hash and case references verified')
    return {
        'version': pointer['registry_version'],
        'cases': cases,
        'artifact': ref
    }


async def load_index(session):
    """Load the persistent case index. None means migration has not been completed."""
    state = await load_registry_state(session)
    return None if state is None else state['cases']


async def publish_registry(session, cases, version):
    """Write a versioned registry artifact, then publish its discoverable Meko pointer."""
    cases = validate_index(cases)
    payload = {
        'schema_version': 1,
        'registry_key': REGISTRY_KEY,
        'registry_version': version,
        'updated_at': now(),
        'cases': cases
    }
    raw = raw_bytes(payload)
    if len(raw) >= 1_000_000:
        raise ValueError('Persistent case registry is too large')
    gateway = SecurityGateway(session, 'care_plan')
    cid = await conversation(gateway)
    filename = f'medguardian_decision_evolution_registry_v{version}.json'
    uploaded = await tool(gateway, 'artifact_put', cid,
                          filename=filename,
                          content_base64=base64.b64encode(raw).decode('ascii'),
                          content_type='application/json')
    content_hash = uploaded.get('content_hash') if isinstance(uploaded, dict) else None
    artifact_id = uploaded.get('artifact_id') if isinstance(uploaded, dict) else None
    if content_hash != digest(raw) or not artifact_id:
        raise ValueError('Persistent registry upload could not be verified')

    artifact_ref = {
        'content_hash': content_hash,
        'artifact_id': artifact_id,
        'size_bytes': len(raw),
        'filename': filename
    }
    metadata = {
        'record_type': REGISTRY_RECORD_TYPE,
        'registry_key': REGISTRY_KEY,
        'registry_version': version,
        'patient_id': PATIENT,
        'synthetic': True,
        'artifact': artifact_ref
    }
    await tool(gateway, 'memory_add', cid,
               text=(f'{REGISTRY_QUERY}. Persistent synthetic registry pointer. '
                     f'Version {version}. Artifact SHA-256 {content_hash}.'),
               metadata=json.dumps(metadata))
    write_audit('care_plan', 'clinical', 'evolution_registry_put', 'WRITE_RETURNED',
                'Versioned registry artifact and pointer submitted to Meko')
    return {'version': version, 'cases': cases, 'artifact': artifact_ref}


async def save_case(session, case, expected=None, known_state=None):
    # Reuse a just-verified state within one user action. This avoids depending
    # on immediate Meko memory-search indexing between successive writes.
    state = known_state if known_state is not None else await load_registry_state(session)
    if state is None:
        raise RuntimeError('Persistent case registry is not initialized; migrate the original local index first')
    cases = state['cases']
    key = case['case_id']
    if cases.get(key) != expected:
        raise RuntimeError('Case changed; reload saved case before writing')
    updated = deepcopy(cases)
    updated[key] = case
    return await publish_registry(session, updated, state['version'] + 1)


async def migrate_local_index(session, local_path):
    """One-time, non-destructive migration. Never overwrites an existing remote registry."""
    local_cases = load_local_index(local_path)
    state = await load_registry_state(session)
    if state is not None:
        if state['cases'] == local_cases:
            return {'status': 'ALREADY_MIGRATED', 'case_count': len(local_cases),
                    'registry_version': state['version']}
        raise RuntimeError('A different remote registry already exists; refusing to overwrite it')
    published = await publish_registry(session, local_cases, 1)
    return {'status': 'MIGRATION_SUBMITTED', 'case_count': len(local_cases),
            'registry_version': published['version'], 'artifact_hash': published['artifact']['content_hash']}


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
    # Do not create orphaned snapshots if the persistent registry has not been migrated.
    registry_state = await load_registry_state(session)
    if registry_state is None:
        raise RuntimeError('Persistent case registry is not initialized; migrate the original local index first')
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
    await save_case(session, case, known_state=registry_state)
    return case_id


async def load_case(session, case_id):
    registry_state = await load_registry_state(session)
    cases = None if registry_state is None else registry_state['cases']
    if cases is None or case_id not in cases:
        raise KeyError('Saved case is not present in the persistent registry')
    case = cases[case_id]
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
    return {'index':case,'snapshots':snapshots,'reviews':reviews,'registry_state':registry_state}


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
    await save_case(session,new,case,known_state=view['registry_state'])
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
    registry_state = await save_case(session,new,case,known_state=view['registry_state'])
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
    registry_state = await save_case(session,completed,new,known_state=registry_state)
    traced = deepcopy(completed)
    try:
        result = await record_decision(gateway,cid,PATIENT,'Save synthetic evidence-aware review',
                    {'case_id':case_id,'decision_id':payload['decision_id'],'version':snap['version'],
                     'snapshot_hash':payload['snapshot_hash'],'review_hash':ref['content_hash'],'revalidation':affected},
                    'Compare explicit rule dependencies across verified context versions; preserve prior evidence.')
        traced['reviews'][-1]['trace_status'] = 'ACCEPTED' if isinstance(result,dict) and result.get('status')=='accepted' else 'UNCONFIRMED'
    except Exception as error:
        traced['reviews'][-1]['trace_status'] = 'UNCONFIRMED_'+type(error).__name__
    await save_case(session,traced,completed,known_state=registry_state)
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
