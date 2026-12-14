
from context_engine import get_patient_context

from agents.utils import (
    extract_fields,
    is_missing,
    as_list,
    get_sources
)


async def run_clinical_agent(session, patient_id):

    context = await get_patient_context(
        session,
        role="clinical",
        datapack="clinical",
        patient_id=patient_id
    )

    fields = extract_fields(context)

    required_fields = [
        "age",
        "sex",
        "blood_group",
        "medical_history",
        "allergies",
        "hemoglobin_g_dl",
        "hba1c_percent"
    ]

    missing_information = [
        field
        for field in required_fields
        if is_missing(fields.get(field))
    ]

    return {
        "agent": "Clinical Agent",
        "patient_id": patient_id,
        "status": context["status"],

        "summary": {
            "age": fields.get("age"),
            "sex": fields.get("sex"),
            "blood_group": fields.get("blood_group"),

            "medical_history": as_list(
                fields.get("medical_history")
            ),

            "allergies": as_list(
                fields.get("allergies")
            ),

            "lab_results": {
                "hemoglobin_g_dl":
                    fields.get("hemoglobin_g_dl"),

                "hba1c_percent":
                    fields.get("hba1c_percent")
            }
        },

        "missing_information": missing_information,

        "conversation_id":
            context.get("conversation_id"),

        "sources": get_sources(context)
    }
