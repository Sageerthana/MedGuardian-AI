"""Trusted owner-only provisioning of synthetic source records (not ground truth)."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from artifact_pilot import (CATEGORIES, load_records, serialize, upload_record,
                            create_conversation)
from config import DATAPACKS
from meko_client import meko_session
from structured_context import FULL_REGISTRY_FILE, REGISTRY_FILE, validate_record

CHECKPOINT = FULL_REGISTRY_FILE.with_name('artifact_registry_full.pending.json')
EXPECTED_IDS = {f'P{i:03d}' for i in range(2, 102)}


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2), encoding='utf-8')
    tmp.replace(path)


def source_hash(category, record):
    raw = serialize({'schema_version': 1, 'project': 'MedGuardian AI',
                     'category': category, 'patient_id': record['patient_id'],
                     'synthetic': True, 'record': record})
    return hashlib.sha256(raw).hexdigest(), len(raw)


def preflight():
    sources = {}
    for category in CATEGORIES:
        records = load_records(category)
        ids = [r['patient_id'] for r in records]
        if len(ids) != 100 or set(ids) != EXPECTED_IDS:
            raise ValueError(f'{category}: expected exactly P002–P101 once each')
        for record in records:
            pid = record['patient_id']
            validate_record(record, category, pid)
            digest, size = source_hash(category, record)
            if not 0 < size < 1_000_000:
                raise ValueError('Inline artifact size exceeded')
            sources[category, pid] = (record, digest, size)
    return sources


def validate_entry(entry, sources):
    key = entry['category'], entry['patient_id']
    if key not in sources:
        raise ValueError(f'Unexpected registry key: {key}')
    record, digest, size = sources[key]
    if (entry.get('datapack_id') != DATAPACKS[key[0]]
            or entry.get('record_id') != record['record_id']
            or entry.get('content_hash') != digest
            or entry.get('size_bytes') != size
            or not isinstance(entry.get('artifact_id'), str)
            or not entry['artifact_id']):
        raise ValueError(f'Registry entry no longer matches source: {key}')
    return key


def read_entries(path, sources):
    entries = {}
    if path.is_file():
        raw = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw, list):
            raise ValueError('Registry must be a list')
        for entry in raw:
            key = validate_entry(entry, sources)
            if key in entries:
                raise ValueError(f'Duplicate registry entry: {key}')
            entries[key] = entry
    return entries


async def provision(sources):
    if FULL_REGISTRY_FILE.is_file():
        existing = read_entries(FULL_REGISTRY_FILE, sources)
        if set(existing) != set(sources):
            raise ValueError('Existing full registry has incomplete coverage; stop and inspect')
        print('Full registry already exists and matches all 300 local source records.')
        print('Run live benchmark to verify remote retrieval.')
        return
    entries = read_entries(REGISTRY_FILE, sources)
    pending = read_entries(CHECKPOINT, sources)
    for key, entry in pending.items():
        if key in entries and entries[key] != entry:
            raise ValueError(f'Conflicting checkpoint entry: {key}')
        entries[key] = entry
    atomic_json(CHECKPOINT, list(entries.values()))
    print(f'Validated registry references: {len(entries)}/300')
    async with meko_session() as session:
        for category in CATEGORIES:
            todo = [key for key in sources if key[0] == category and key not in entries]
            if not todo:
                continue
            conversation = await create_conversation(session, category)
            for key in sorted(todo):
                record = sources[key][0]
                entry = await upload_record(session, category, record, conversation)
                validate_entry(entry, sources)
                entries[key] = entry
                atomic_json(CHECKPOINT, list(entries.values()))
                print(f'Provisioning checkpoint: {len(entries)}/300', flush=True)
    if set(entries) != set(sources):
        raise RuntimeError('Registry coverage incomplete')
    atomic_json(FULL_REGISTRY_FILE, [entries[key] for key in sorted(entries)])
    print('FULL REGISTRY READY:', FULL_REGISTRY_FILE)
    print('Registered records:', len(entries))
    print('Registration is not a live accuracy benchmark. Run evaluation next.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='Actually upload missing synthetic records')
    args = parser.parse_args()
    sources = preflight()
    print('Preflight passed:', len(sources), 'synthetic source records')
    if args.full:
        asyncio.run(provision(sources))
    else:
        print('Dry run: no Meko requests made. Use --full to provision.')
