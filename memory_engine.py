
import json
import re
import base64

from datetime import datetime, timezone
from uuid import uuid4

from config import DATAPACKS, AGENT_IDS
from context_engine import create_agent_conversation
from patient_retrieval import extract_response


MEMORY_AGENT = AGENT_IDS["care_plan"]
CLINICAL_DATAPACK = DATAPACKS["clinical"]


def timestamp():

    return datetime.now(timezone.utc).isoformat()


# Execute a Meko tool and check for errors
async def call_meko(session, tool_name, arguments):

    result = await session.call_tool(
        tool_name,
        arguments=arguments
    )

    data = extract_response(result)

    if getattr(result, "isError", False):
        raise RuntimeError(f"{tool_name} failed")

    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(
            f"{tool_name}: {data['error']}"
        )

    return data


# Record an interaction in Meko
async def record_decision(
    session,
    conversation_id,
    patient_id,
    user_input,
    output,
    explanation
):

    return await call_meko(
        session,
        "conversation_add_message",
        {
            "conversation_id": conversation_id,
            "agent_id": MEMORY_AGENT,
            "datapack_id": CLINICAL_DATAPACK,
            "input": user_input,
            "output": json.dumps(
                output,
                ensure_ascii=False
            ),
            "reasoning": explanation,
            "metadata": json.dumps({
                "patient_id": patient_id,
                "synthetic": True,
                "timestamp": timestamp()
            })
        }
    )


# Preserve a decision as a report artifact
async def store_artifact(
    session,
    conversation_id,
    decision
):

    content = json.dumps(
        decision,
        indent=4,
        ensure_ascii=False
    ).encode("utf-8")

    encoded_content = base64.b64encode(
        content
    ).decode("ascii")

    filename = (
        f"{decision['patient_id']}_"
        f"{decision['decision_id']}.json"
    )

    return await call_meko(
        session,
        "artifact_put",
        {
            "filename": filename,
            "content_base64": encoded_content,
            "content_type": "application/json",
            "conversation_id": conversation_id,
            "datapack_id": CLINICAL_DATAPACK,
            "agent_id": MEMORY_AGENT
        }
    )


# Save a simulated reviewer decision
async def save_verified_decision(
    session,
    patient_id,
    clinical_workflow_report,
    reviewer_decision
):

    if not re.fullmatch(r"P\d{3}", patient_id):
        raise ValueError("Invalid patient ID")

    if clinical_workflow_report.get(
        "patient_id"
    ) != patient_id:

        raise ValueError("Patient mismatch")

    care_plan = clinical_workflow_report.get(
        "care_plan", {}
    )

    for key in [
        "clinical_report",
        "pharmacy_report",
        "care_plan"
    ]:

        if clinical_workflow_report.get(
            key, {}
        ).get("patient_id") != patient_id:

            raise ValueError(
                "Agent report patient mismatch"
            )

    if not care_plan.get("sources"):
        raise ValueError("No source evidence")

    for key in [
        "clinical_report",
        "pharmacy_report"
    ]:

        if clinical_workflow_report[key].get(
            "status"
        ) != "MATCH_FOUND":

            raise ValueError(
                "Incomplete source context"
            )

    if not reviewer_decision.strip():
        raise ValueError("Review decision required")

    conversation_id = (
        await create_agent_conversation(
            session,
            role="care_plan",
            datapack="clinical"
        )
    )

    decision = {
        "decision_id": str(uuid4()),
        "patient_id": patient_id,
        "decision_type": "SIMULATED_REVIEW",
        "review_status": "DEMO_CONFIRMED",
        "reviewer": "Simulated clinician",
        "decision": reviewer_decision,
        "timestamp": timestamp(),
        "synthetic": True,
        "care_plan": care_plan,
        "original_report": clinical_workflow_report
    }

    # Preserve evidence before writing memory
    artifact = await store_artifact(
        session,
        conversation_id,
        decision
    )

    print("\nArtifact response:")

    print(json.dumps(
        artifact,
        indent=4,
        ensure_ascii=False
    ))

    memory_text = (
        f"Synthetic patient {patient_id}. "
        f"Simulated clinician review. "
        f"Decision ID: {decision['decision_id']}. "
        f"Decision: {reviewer_decision}. "
        f"Recorded at: {decision['timestamp']}. "
        "Historical review only. "
        "Recheck against current evidence. "
        "Not a treatment recommendation."
    )

    memory_result = await call_meko(
        session,
        "memory_add",
        {
            "text": memory_text,
            "conversation_id": conversation_id,
            "agent_id": MEMORY_AGENT,
            "datapack_id": CLINICAL_DATAPACK,
            "metadata": json.dumps({
                "patient_id": patient_id,
                "decision_id": decision["decision_id"],
                "decision_type": "SIMULATED_REVIEW",
                "synthetic": True,
                "artifact": artifact
            })
        }
    )

    trace_result = await record_decision(
        session,
        conversation_id,
        patient_id,
        "Record simulated clinician review",
        {
            "decision": decision,
            "artifact": artifact,
            "memory_result": memory_result
        },
        (
            "A simulated reviewer confirmed a "
            "decision for the retrieved synthetic "
            "patient evidence. The original report "
            "was preserved before writing memory."
        )
    )

    return {
        "status": "WRITE_REQUEST_COMPLETED",
        "patient_id": patient_id,
        "decision_id": decision["decision_id"],
        "conversation_id": conversation_id,
        "memory_result": memory_result,
        "artifact_result": artifact,
        "trace_result": trace_result
    }


# Search previous decisions

def filter_patient_memories(response, patient_id):

    accepted = []
    rejected = 0

    for item in response.get("results", []):

        metadata = item.get("metadata") or {}

        text = item.get("memory", "")

        mentioned_patients = set(
            re.findall(
                r"\bP\d{3}\b",
                text,
                flags=re.IGNORECASE
            )
        )

        mentioned_patients = {
            p.upper()
            for p in mentioned_patients
        }

        valid = (
            metadata.get("patient_id") == patient_id
            and metadata.get("synthetic") is True
            and metadata.get("decision_type")
                == "SIMULATED_REVIEW"
            and metadata.get("meko_datapack_id")
                == CLINICAL_DATAPACK
            and item.get("agent_id") == MEMORY_AGENT
            and mentioned_patients == {patient_id}
            and bool(metadata.get("decision_id"))
            and bool(item.get("id"))
        )

        if not valid:

            rejected += 1
            continue

        accepted.append({
            "memory_id": item["id"],
            "patient_id": patient_id,
            "decision_id": metadata["decision_id"],
            "memory": text,
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "artifact": metadata.get("artifact"),
            "source_conversation": item.get("run_id"),
            "score": item.get("score")
        })

    accepted.sort(
        key=lambda item: item.get("created_at") or "",
        reverse=True
    )

    return {
        "patient_id": patient_id,

        "status": (
            "VERIFIED_MEMORY_FOUND"
            if accepted
            else "NO_VERIFIED_MEMORY"
        ),

        "total_retrieved": len(
            response.get("results", [])
        ),

        "accepted_memories": len(accepted),
        "rejected_memories": rejected,
        "memories": accepted
    }


async def search_patient_memory(
    session,
    patient_id
):

    if not re.fullmatch(r"P\d{3}", patient_id):
        raise ValueError("Invalid patient ID")

    conversation_id = (
        await create_agent_conversation(
            session,
            role="care_plan",
            datapack="clinical"
        )
    )

    response = await call_meko(
        session,
        "memory_search",
        {
            "query": (
                f"Synthetic patient {patient_id} "
                "simulated clinician review decision"
            ),
            "conversation_id": conversation_id,
            "agent_id": MEMORY_AGENT,
            "datapack_id": CLINICAL_DATAPACK,
            "limit": 20
        }
    )

    validated = filter_patient_memories(
        response,
        patient_id
    )

    validated["conversation_id"] = conversation_id

    return validated


async def verify_memory_artifact(
    session,
    patient_id,
    memory
):

    import hashlib

    artifact = memory.get("artifact") or {}

    content_hash = artifact.get("content_hash")

    if not content_hash:

        return {
            "status": "ARTIFACT_REFERENCE_MISSING"
        }

    conversation_id = (
        await create_agent_conversation(
            session,
            role="care_plan",
            datapack="clinical"
        )
    )

    response = await call_meko(
        session,
        "artifact_get",
        {
            "content_hash": content_hash,
            "conversation_id": conversation_id,
            "datapack_id": CLINICAL_DATAPACK,
            "agent_id": MEMORY_AGENT
        }
    )

    encoded = response.get("content_base64")

    if not encoded:

        return {
            "status": "ARTIFACT_CONTENT_UNAVAILABLE",
            "response_keys": list(response.keys())
        }

    raw_bytes = base64.b64decode(
        encoded,
        validate=True
    )

    calculated_hash = hashlib.sha256(
        raw_bytes
    ).hexdigest()

    if calculated_hash != content_hash:

        return {
            "status": "ARTIFACT_HASH_MISMATCH"
        }

    decision = json.loads(
        raw_bytes.decode("utf-8")
    )

    valid = (
        decision.get("patient_id") == patient_id
        and decision.get("decision_id")
            == memory.get("decision_id")
        and decision.get("synthetic") is True
        and decision.get("decision_type")
            == "SIMULATED_REVIEW"
    )

    if not valid:

        return {
            "status": "ARTIFACT_IDENTITY_MISMATCH"
        }

    return {
        "status": "ARTIFACT_VERIFIED",
        "patient_id": patient_id,
        "decision_id": decision["decision_id"],
        "content_hash": calculated_hash,
        "original_decision": decision.get("decision"),
        "timestamp": decision.get("timestamp")
    }

async def recall_verified_history(
    session,
    patient_id
):

    memory_report = await search_patient_memory(
        session,
        patient_id
    )

    history = []
    failed_verifications = []

    for memory in memory_report["memories"]:

        try:

            verification = (
                await verify_memory_artifact(
                    session,
                    patient_id,
                    memory
                )
            )

            if verification["status"] != "ARTIFACT_VERIFIED":

                failed_verifications.append({
                    "memory_id": memory["memory_id"],
                    "status": verification["status"]
                })

                continue

            history.append({
                "memory_id": memory["memory_id"],
                "decision_id": memory["decision_id"],
                "decision": verification["original_decision"],
                "timestamp": verification["timestamp"],
                "artifact_hash": verification["content_hash"],
                "source_conversation":
                    memory["source_conversation"],
                "evidence_status": "ARTIFACT_VERIFIED"
            })

        except Exception as error:

            failed_verifications.append({
                "memory_id": memory["memory_id"],
                "status": "VERIFICATION_FAILED",
                "error_type": type(error).__name__
            })

    history.sort(
        key=lambda item: item.get("timestamp") or "",
        reverse=True
    )

    if failed_verifications:
        status = "HISTORY_VERIFICATION_INCOMPLETE"

    elif history:
        status = "VERIFIED_HISTORY_FOUND"

    else:
        status = "NO_VERIFIED_HISTORY"

    return {
        "patient_id": patient_id,
        "status": status,
        "total_retrieved":
            memory_report["total_retrieved"],
        "rejected_memories":
            memory_report["rejected_memories"],
        "verified_decisions": len(history),
        "history": history,
        "failed_verifications": failed_verifications,
        "disclaimer": (
            "Historical simulated reviews only. "
            "Current evidence must be evaluated "
            "independently."
        )
    }
