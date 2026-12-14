
import asyncio
import json
import re
import os

from settings import get_setting

from meko_client import meko_session
from patient_retrieval import extract_response
from patient_guard import filter_patient_records

from config import (
    DATAPACKS,
    ROLE_PERMISSIONS,
    AGENT_IDS,
    SEARCH_QUERIES
)


# Application-level permission checking
def check_permission(role, datapack):

    return datapack in ROLE_PERMISSIONS.get(
        role, []
    )


# Create an agent-specific conversation
async def create_agent_conversation(
    session,
    role,
    datapack
):

    if not check_permission(role, datapack):
        raise PermissionError("Access denied")

    result = await session.call_tool(
        "conversation_create",
        arguments={
            "agent_id": AGENT_IDS[role],
            "title": f"MedGuardian - {role} agent",
            "datapack_id": DATAPACKS[datapack]
        }
    )

    data = extract_response(result)

    conversation_id = data.get("id")

    if not conversation_id:
        raise RuntimeError(
            "Conversation creation failed"
        )

    return conversation_id


# Check whether expected fields were retrieved
def check_completeness(datapack, records):

    required_fields = {
        "clinical": [
            "medical history",
            "allergies",
            "hemoglobin_g_dl",
            "hba1c_percent"
        ],

        "pharmacy": [
            "medications",
            "allergies",
            "prescription status"
        ],

        "billing": [
            "invoice amount inr",
            "insurance status",
            "payment status"
        ]
    }

    combined_text = "\n".join(
        record["content"]
        for record in records
    ).lower()

    combined_text = combined_text.replace("_", " ")

    missing_fields = []

    for field in required_fields[datapack]:

        normalized_field = field.replace("_", " ")

        if normalized_field not in combined_text:
            missing_fields.append(field)

    return missing_fields


# Universal context retrieval
async def get_knowledge_context(
    session,
    role,
    datapack,
    patient_id
):

    if not re.fullmatch(r"P\d{3}", patient_id):

        return {
            "status": "INVALID_PATIENT_ID",
            "records": []
        }

    if not check_permission(role, datapack):

        return {
            "status": "ACCESS_DENIED",
            "role": role,
            "requested_datapack": datapack,
            "patient_id": patient_id,
            "records": []
        }

    conversation_id = (
        await create_agent_conversation(
            session,
            role,
            datapack
        )
    )

    collected = {}

    total_retrieved = 0
    total_rejected = 0

    search_log = []

    # Execute multiple targeted queries
    for template in SEARCH_QUERIES[datapack]:

        query = template.format(
            patient_id=patient_id,
            number=patient_id[1:]
        )

        result = await session.call_tool(
            "knowledgebase_search",
            arguments={
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": DATAPACKS[datapack],
                "agent_id": AGENT_IDS[role],
                "limit": 30 if datapack == "clinical" else 20
            }
        )

        response = extract_response(result)

        validated = filter_patient_records(
            response,
            patient_id
        )

        total_retrieved += validated["total_retrieved"]
        total_rejected += validated["rejected_chunks"]

        # Remove duplicate chunks
        for record in validated["records"]:

            chunk_id = record["chunk_id"]

            if chunk_id:
                collected[chunk_id] = record

        search_log.append({
            "query": query,
            "retrieved": validated["total_retrieved"],
            "accepted": validated["accepted_chunks"],
            "rejected": validated["rejected_chunks"]
        })

        # Stop searching if expected fields are found
        missing = check_completeness(
            datapack,
            list(collected.values())
        )

        if collected and not missing:
            break

    records = list(collected.values())

    missing_fields = check_completeness(
        datapack,
        records
    )

    if not records:
        status = "NO_VERIFIED_RECORD"

    elif missing_fields:
        status = "PARTIAL_CONTEXT"

    else:
        status = "MATCH_FOUND"

    return {
        "patient_id": patient_id,
        "role": role,
        "datapack": datapack,
        "conversation_id": conversation_id,
        "status": status,
        "total_retrieved": total_retrieved,
        "accepted_unique_chunks": len(records),
        "rejected_chunks": total_rejected,
        "missing_fields": missing_fields,
        "search_log": search_log,
        "records": records
    }


def retrieval_mode():
    mode = str(get_setting("MEDGUARDIAN_RETRIEVAL", "artifact")).strip().lower()
    if mode not in {"artifact", "knowledge"}:
        raise ValueError("MEDGUARDIAN_RETRIEVAL must be artifact or knowledge")
    return mode


async def get_patient_context(session, role, datapack, patient_id):
    """Exact patient retrieval by default; legacy search is explicit opt-in."""
    from security_gateway import SecurityGateway, write_audit
    from structured_context import ArtifactNotRegistered

    def unavailable(status):
        return {"patient_id": patient_id, "role": role, "datapack": datapack,
                "status": status, "records": []}

    if not isinstance(session, SecurityGateway):
        raise PermissionError("Role-bound SecurityGateway required")
    if session.role != role or not check_permission(role, datapack):
        write_audit(session.role, datapack, "patient_context", "DENIED", "Role or datapack mismatch")
        return unavailable("ACCESS_DENIED")
    if not re.fullmatch(r"P\d{3}", patient_id):
        return unavailable("INVALID_PATIENT_ID")
    if retrieval_mode() == "knowledge":
        return await get_knowledge_context(session, role, datapack, patient_id)

    try:
        verified = await session.retrieve_patient_artifact(patient_id, datapack)
    except ArtifactNotRegistered:
        return unavailable("NO_VERIFIED_RECORD")
    # All other failures propagate: never hide integrity, registry or transport
    # failures with a search fallback or a read from the evaluation dataset.
    if verified.get("status") != "VERIFIED_ARTIFACT":
        raise ValueError("Unverified patient artifact")
    return {
        "patient_id": patient_id,
        "role": role,
        "datapack": datapack,
        "status": "MATCH_FOUND",
        "retrieval_mode": "artifact",
        "conversation_id": verified["conversation_id"],
        "records": [{
            "content": json.dumps(verified["record"], ensure_ascii=False),
            "source": verified["source"]
        }],
        "missing_fields": [],
    }


# Integration testing
async def main():

    print("=" * 55)
    print("MEDGUARDIAN AI - CONTEXT ENGINE V2")
    print("=" * 55)

    patient_id = input(
        "Enter patient ID: "
    ).strip().upper()

    test_cases = [
        ("clinical", "clinical"),
        ("pharmacy", "pharmacy"),
        ("billing", "billing"),
        ("billing", "clinical")
    ]

    from security_gateway import SecurityGateway

    async with meko_session() as session:

        print("\nConnected to Meko!")

        for role, datapack in test_cases:

            print("\n" + "=" * 55)
            print("AGENT:", role.upper())
            print("DATAPACK:", datapack.upper())
            print("=" * 55)

            context = await get_patient_context(
                SecurityGateway(session, role),
                role,
                datapack,
                patient_id
            )

            print(json.dumps(
                context,
                indent=4,
                ensure_ascii=False
            ))

        print("\nAll context tests completed.")


if __name__ == "__main__":
    asyncio.run(main())
