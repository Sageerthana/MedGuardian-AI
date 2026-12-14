
from agents.pharmacy_agent import detect_conflicts


def run_care_plan_agent(
    patient_id,
    clinical_report,
    pharmacy_report
):

    for report in [clinical_report, pharmacy_report]:

        if report.get("patient_id") != patient_id:

            return {
                "agent": "Care Plan Agent",
                "status": "PATIENT_MISMATCH",
                "review_tasks": []
            }

    clinical_allergies = clinical_report.get(
        "summary", {}
    ).get("allergies", [])

    pharmacy_allergies = pharmacy_report.get(
        "allergies", []
    )

    combined_allergies = sorted(set(
        clinical_allergies + pharmacy_allergies
    ))

    medications = pharmacy_report.get(
        "medications", []
    )

    conflicts = detect_conflicts(
        medications,
        combined_allergies
    )

    review_tasks = []

    # Detect medication conflicts
    for conflict in conflicts:

        review_tasks.append({
            "priority": "HIGH",
            "category": "MEDICATION_REVIEW",
            "task": (
                conflict["message"] +
                " Request clinician verification."
            )
        })

    # Detect missing information
    for report in [clinical_report, pharmacy_report]:

        for field in report.get(
            "missing_information", []
        ):

            review_tasks.append({
                "priority": "REVIEW",
                "category": "MISSING_INFORMATION",
                "task": f"Verify or obtain {field}."
            })

    # Detect inconsistent allergy records
    clinical_set = {
        a.lower().strip()
        for a in clinical_allergies
    }

    pharmacy_set = {
        a.lower().strip()
        for a in pharmacy_allergies
    }

    if clinical_set != pharmacy_set:

        review_tasks.append({
            "priority": "HIGH",
            "category": "ALLERGY_DISCREPANCY",
            "task": (
                "Clinical and pharmacy allergy "
                "records differ. Verify both sources."
            )
        })

    # Detect incomplete retrieval
    for report in [clinical_report, pharmacy_report]:

        if report.get("status") != "MATCH_FOUND":

            review_tasks.append({
                "priority": "HIGH",
                "category": "INCOMPLETE_CONTEXT",
                "task": (
                    "Incomplete context from " +
                    report["agent"]
                )
            })

    return {
        "agent": "Care Plan Agent",
        "patient_id": patient_id,

        "status": (
            "REVIEW_REQUIRED"
            if review_tasks
            else "NO_RULE_FLAGS_DETECTED"
        ),

        "coordinated_allergies": combined_allergies,
        "medication_conflicts": conflicts,
        "review_tasks": review_tasks,

        "source_conversations": [
            clinical_report.get("conversation_id"),
            pharmacy_report.get("conversation_id")
        ],

        "sources": (
            clinical_report.get("sources", []) +
            pharmacy_report.get("sources", [])
        ),

        "disclaimer": (
            "Synthetic demonstration. "
            "Not a treatment recommendation."
        )
    }
