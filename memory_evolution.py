
import json
import re

from uuid import uuid4

from memory_engine import (
    recall_verified_history,
    store_artifact,
    record_decision,
    call_meko,
    timestamp,
    MEMORY_AGENT,
    CLINICAL_DATAPACK
)

from context_engine import create_agent_conversation


async def revise_review_decision(
    session,
    patient_id,
    previous_decision_id,
    revised_decision,
    revision_reason
):

    if not re.fullmatch(r"P\d{3}", patient_id):
        raise ValueError("Invalid patient ID")

    if not revised_decision.strip():
        raise ValueError("Revised decision required")

    if not revision_reason.strip():
        raise ValueError("Revision reason required")

    history_report = await recall_verified_history(
        session,
        patient_id
    )

    if history_report["failed_verifications"]:
        raise RuntimeError(
            "Resolve history verification failures first"
        )

    history = history_report["history"]

    previous = next(
        (
            item for item in history
            if item["decision_id"] == previous_decision_id
        ),
        None
    )

    if previous is None:

        raise ValueError(
            "Previous verified decision not found"
        )

    for value in [revised_decision, revision_reason]:

        mentioned = {
            item.upper()
            for item in re.findall(
                r"\bP\d{3}\b",
                value,
                flags=re.IGNORECASE
            )
        }

        if mentioned - {patient_id}:
            raise ValueError("Patient identity mismatch")

    conversation_id = (
        await create_agent_conversation(
            session,
            role="care_plan",
            datapack="clinical"
        )
    )

    new_decision = {
        "decision_id": str(uuid4()),
        "patient_id": patient_id,
        "decision_type": "SIMULATED_REVIEW",
        "review_status": "DEMO_REVISION",
        "reviewer": "Simulated clinician",
        "synthetic": True,
        "timestamp": timestamp(),
        "decision": revised_decision,
        "revision_reason": revision_reason,
        "supersedes_decision_id":
            previous_decision_id,
        "previous_artifact_hash":
            previous["artifact_hash"],
        "previous_decision":
            previous["decision"],
        "disclaimer": (
            "Synthetic review revision. "
            "Not a treatment authorization."
        )
    }

    # Preserve the new decision and its history link.
    artifact = await store_artifact(
        session,
        conversation_id,
        new_decision
    )

    memory_text = (
        f"Synthetic patient {patient_id}. "
        f"Simulated clinician review revision. "
        f"Decision ID: {new_decision['decision_id']}. "
        f"Supersedes decision: {previous_decision_id}. "
        f"Decision: {revised_decision}. "
        f"Revision reason: {revision_reason}. "
        f"Recorded at: {new_decision['timestamp']}. "
        "Historical review only. "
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
                "decision_id":
                    new_decision["decision_id"],
                "decision_type": "SIMULATED_REVIEW",
                "synthetic": True,
                "supersedes_decision_id":
                    previous_decision_id,
                "artifact": artifact
            })
        }
    )

    trace_result = await record_decision(
        session,
        conversation_id,
        patient_id,
        "Record simulated review revision",
        new_decision,
        (
            "The previous decision artifact was "
            "verified before recording a linked "
            "revision. Original evidence was "
            "preserved."
        )
    )

    return {
        "status": "REVISION_WRITE_COMPLETED",
        "patient_id": patient_id,
        "previous_decision_id": previous_decision_id,
        "new_decision_id": new_decision["decision_id"],
        "conversation_id": conversation_id,
        "artifact": artifact,
        "memory_result": memory_result,
        "trace_result": trace_result
    }
