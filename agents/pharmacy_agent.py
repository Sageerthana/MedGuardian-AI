
from context_engine import get_patient_context

from agents.utils import (
    extract_fields,
    as_list,
    is_missing,
    get_sources
)


# Limited demonstration rule set
ALLERGY_RULES = {
    "penicillin": [
        "amoxicillin",
        "ampicillin",
        "penicillin"
    ]
}


def detect_conflicts(medications, allergies):

    conflicts = []

    for allergy in allergies:

        allergy_name = allergy.lower().strip()

        related_drugs = ALLERGY_RULES.get(
            allergy_name, []
        )

        for medication in medications:

            medication_name = medication.lower().strip()

            if medication_name in related_drugs:

                conflicts.append({
                    "type": "MEDICATION_ALLERGY_CONFLICT",
                    "medication": medication,
                    "reported_allergy": allergy,
                    "priority": "REVIEW_REQUIRED",
                    "message": (
                        f"Potential conflict between "
                        f"{medication} and reported "
                        f"{allergy} allergy."
                    )
                })

    return conflicts


async def run_pharmacy_agent(session, patient_id):

    context = await get_patient_context(
        session,
        role="pharmacy",
        datapack="pharmacy",
        patient_id=patient_id
    )

    fields = extract_fields(context)

    medications = as_list(
        fields.get("medications")
    )

    allergies = as_list(
        fields.get("allergies")
    )

    conflicts = detect_conflicts(
        medications,
        allergies
    )

    missing_information = [
        field
        for field in [
            "medications",
            "allergies",
            "prescription_status"
        ]
        if is_missing(fields.get(field))
    ]

    return {
        "agent": "Pharmacy Agent",
        "patient_id": patient_id,
        "status": context["status"],
        "medications": medications,
        "allergies": allergies,

        "prescription_status":
            fields.get("prescription_status"),

        "conflicts": conflicts,

        "missing_information": missing_information,

        "conversation_id":
            context.get("conversation_id"),

        "sources": get_sources(context)
    }
