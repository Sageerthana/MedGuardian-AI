
import asyncio
import base64
import hashlib
import json

from pathlib import Path

from meko_client import meko_session
from patient_retrieval import extract_response
from config import DATAPACKS


BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"

REGISTRY_FILE = (
    BASE_DIR / "evaluation" /
    "artifact_registry_pilot.json"
)

PATIENTS = ["P016", "P077"]

CATEGORIES = [
    "clinical",
    "pharmacy",
    "billing"
]

AGENT_ID = "medguardian:artifact_pilot"


def load_records(category):

    path = (
        DATA_DIR / category /
        f"{category}_records.json"
    )

    data = json.loads(
        path.read_text(encoding="utf-8-sig")
    )

    if isinstance(data, dict):
        data = data["records"]

    return data


def serialize(data):

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False
    ).encode("utf-8")


async def call_meko(session, tool, arguments):

    result = await session.call_tool(
        tool,
        arguments=arguments
    )

    response = extract_response(result)

    if not isinstance(response, dict):
        raise RuntimeError(
            f"Unexpected response from {tool}"
        )

    if response.get("error"):
        raise RuntimeError(
            f"Meko error from {tool}"
        )

    return response


async def create_conversation(session, category):

    response = await call_meko(
        session,
        "conversation_create",
        {
            "agent_id": AGENT_ID,
            "title": (
                f"Artifact pilot - {category}"
            ),
            "datapack_id": DATAPACKS[category]
        }
    )

    return response["id"]


async def upload_record(
    session,
    category,
    record,
    conversation_id
):

    patient_id = record["patient_id"]

    if record.get("synthetic") is not True:
        raise ValueError(
            "Only synthetic records permitted"
        )

    payload = {
        "schema_version": 1,
        "project": "MedGuardian AI",
        "category": category,
        "patient_id": patient_id,
        "synthetic": True,
        "record": record
    }

    raw = serialize(payload)

    expected_hash = hashlib.sha256(
        raw
    ).hexdigest()

    filename = (
        f"{category}_{patient_id}.json"
    )

    response = await call_meko(
        session,
        "artifact_put",
        {
            "filename": filename,
            "content_base64":
                base64.b64encode(raw).decode("ascii"),
            "content_type": "application/json",
            "conversation_id": conversation_id,
            "datapack_id": DATAPACKS[category],
            "agent_id": AGENT_ID
        }
    )

    returned_hash = response.get(
        "content_hash"
    )

    if returned_hash != expected_hash:

        print(
            "Response fields:",
            list(response.keys())
        )

        raise ValueError(
            "Upload hash verification failed"
        )

    print(
        f"UPLOAD SUCCESS: "
        f"{category} {patient_id}"
    )

    print("Size:", len(raw), "bytes")

    print("SHA-256:", returned_hash)

    return {
        "patient_id": patient_id,
        "category": category,
        "datapack_id": DATAPACKS[category],
        "record_id": record["record_id"],
        "artifact_id": response.get(
            "artifact_id"
        ),
        "content_hash": returned_hash,
        "filename": filename,
        "size_bytes": len(raw)
    }


async def retrieve_record(
    session,
    entry,
    conversation_id
):

    category = entry["category"]

    if entry["datapack_id"] != DATAPACKS[category]:

        raise ValueError(
            "Datapack association mismatch"
        )

    response = await call_meko(
        session,
        "artifact_get",
        {
            "content_hash":
                entry["content_hash"],
            "conversation_id":
                conversation_id,
            "datapack_id":
                entry["datapack_id"],
            "agent_id": AGENT_ID
        }
    )

    encoded = response.get(
        "content_base64"
    )

    if not encoded:

        print(
            "Response fields:",
            list(response.keys())
        )

        raise ValueError(
            "Artifact content was not returned"
        )

    raw = base64.b64decode(
        encoded,
        validate=True
    )

    actual_hash = hashlib.sha256(
        raw
    ).hexdigest()

    data = json.loads(
        raw.decode("utf-8")
    )

    record = data["record"]

    checks = {

        "content_integrity":
            actual_hash ==
            entry["content_hash"],

        "size_integrity":
            len(raw) ==
            entry["size_bytes"],

        "patient_identity":
            data.get("patient_id") ==
            entry["patient_id"]
            and
            record.get("patient_id") ==
            entry["patient_id"],

        "record_identity":
            record.get("record_id") ==
            entry["record_id"],

        "category_identity":
            data.get("category") ==
            category,

        "synthetic_only":
            data.get("synthetic") is True
            and
            record.get("synthetic") is True
    }

    passed = all(checks.values())

    print(
        "\nRETRIEVAL:",
        category,
        entry["patient_id"]
    )

    print(json.dumps(
        checks,
        indent=4
    ))

    print(
        "STATUS:",
        "PASS" if passed else "FAIL"
    )

    return passed


async def test_wrong_datapack(
    session,
    clinical_entry,
    billing_conversation
):

    print("\n" + "=" * 60)
    print("CROSS-DATAPACK SCOPE TEST")
    print("=" * 60)

    try:

        response = await call_meko(
            session,
            "artifact_get",
            {
                "content_hash":
                    clinical_entry["content_hash"],
                "conversation_id":
                    billing_conversation,
                "datapack_id":
                    DATAPACKS["billing"],
                "agent_id": AGENT_ID
            }
        )

        if response.get("content_base64"):

            print(
                "WARNING: Clinical content "
                "returned from billing request."
            )

            return "CONTENT_RETURNED"

        print(
            "No artifact content returned."
        )

        return "NO_CONTENT_RETURNED"

    except Exception as error:

        print(
            "Cross-datapack request failed:",
            type(error).__name__
        )

        return "REQUEST_FAILED"


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - ARTIFACT PILOT")
    print("=" * 60)

    registry = []

    # PHASE 1: Trusted provisioning

    async with meko_session() as session:

        for category in CATEGORIES:

            conversation_id = (
                await create_conversation(
                    session,
                    category
                )
            )

            records = load_records(category)

            for patient_id in PATIENTS:

                matches = [
                    record
                    for record in records
                    if record["patient_id"]
                    == patient_id
                ]

                if len(matches) != 1:

                    raise ValueError(
                        "Expected exactly one record "
                        f"for {category} {patient_id}"
                    )

                entry = await upload_record(
                    session,
                    category,
                    matches[0],
                    conversation_id
                )

                registry.append(entry)

    REGISTRY_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    REGISTRY_FILE.write_text(
        json.dumps(registry, indent=4),
        encoding="utf-8"
    )

    print("\nRegistry saved:", REGISTRY_FILE)

    # PHASE 2: Retrieval in a new session

    print("\n" + "=" * 60)
    print("INDEPENDENT RETRIEVAL SESSION")
    print("=" * 60)

    registry = json.loads(
        REGISTRY_FILE.read_text(
            encoding="utf-8"
        )
    )

    passed = 0

    async with meko_session() as session:

        conversations = {}

        for category in CATEGORIES:

            conversations[category] = (
                await create_conversation(
                    session,
                    category
                )
            )

        for entry in registry:

            try:

                result = await retrieve_record(
                    session,
                    entry,
                    conversations[
                        entry["category"]
                    ]
                )

                passed += int(result)

            except Exception as error:

                print(
                    "RETRIEVAL ERROR:",
                    entry["category"],
                    entry["patient_id"],
                    type(error).__name__
                )

        clinical_entry = next(
            entry
            for entry in registry
            if entry["category"] == "clinical"
        )

        scope_result = await test_wrong_datapack(
            session,
            clinical_entry,
            conversations["billing"]
        )

    print("\n" + "=" * 60)
    print("ARTIFACT PILOT SUMMARY")
    print("=" * 60)

    print("Uploaded records:", len(registry))

    print("Verified retrievals:", passed)

    print(
        "Failed retrievals:",
        len(registry) - passed
    )

    print(
        "Retrieval success rate:",
        f"{passed / len(registry) * 100:.2f}%"
    )

    print(
        "Cross-datapack scope test:",
        scope_result
    )

    print("Registry:", REGISTRY_FILE)


if __name__ == "__main__":
    asyncio.run(main())
