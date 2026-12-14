
import asyncio
import json
import time
import argparse
import re

from pathlib import Path
from datetime import datetime, timezone

from meko_client import meko_session

from orchestrator import (
    clinical_workflow,
    billing_workflow
)

from security_gateway import SecurityGateway

from context_engine import create_agent_conversation, retrieval_mode
from config import DATAPACKS

from memory_engine import record_decision


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
EVALUATION_DIR = BASE_DIR / "evaluation"

EVALUATION_DIR.mkdir(exist_ok=True)


def load_records(path):

    with open(path, encoding="utf-8") as file:

        data = json.load(file)

    if isinstance(data, dict):
        data = data["records"]

    return {
        record["patient_id"]: record
        for record in data
    }


def normalize(value):

    if value is None:
        return None

    text = str(value).strip().lower()

    if text in {
        "", "none", "null",
        "not documented", "unknown", "n/a"
    }:

        return None

    return text


def same_value(actual, expected):

    return normalize(actual) == normalize(expected)


def same_list(actual, expected):

    return {
        normalize(x) for x in actual
    } == {
        normalize(x) for x in expected
    }


def has_sources(report, patient_id, category):
    sources = report.get("sources", [])
    if not sources:
        return False
    prefixes = {"clinical": "CLN", "pharmacy": "PHR", "billing": "BIL"}
    if retrieval_mode() == "artifact":
        return len(sources) == 1 and all(
            item.get("source_type") == "MEKO_ARTIFACT"
            and bool(item.get("artifact_id"))
            and bool(re.fullmatch(r"[a-f0-9]{64}", item.get("content_hash", "")))
            and item.get("integrity_verified") is True
            and item.get("patient_id") == patient_id
            and item.get("category") == category
            and item.get("record_id") == prefixes[category] + patient_id[1:]
            and item.get("datapack_id") == DATAPACKS[category]
            and bool(report.get("conversation_id"))
            and item.get("conversation_id") == report.get("conversation_id")
            for item in sources
        )
    return all(item.get("chunk_id") and item.get("document_id") for item in sources)


def select_patients(truth, full):

    if full:
        return sorted(truth)

    selected = {"P010", "P014", "P021"}

    # Include every combination of the two
    # ground-truth conditions in the pilot.

    for conflict in [True, False]:

        for missing in [True, False]:

            for patient_id, record in truth.items():

                if (
                    record["potential_allergy_conflict"]
                    == conflict
                    and record["missing_HbA1c"]
                    == missing
                ):

                    selected.add(patient_id)
                    break

    return sorted(
        patient_id
        for patient_id in selected
        if patient_id in truth
    )


async def evaluate_patient(
    session,
    patient_id,
    expected_clinical,
    expected_pharmacy,
    expected_billing,
    expected_flags
):

    start = time.perf_counter()

    report = await clinical_workflow(
        session,
        patient_id
    )

    billing_result = await billing_workflow(
        session,
        patient_id
    )

    clinical = report["clinical_report"]
    pharmacy = report["pharmacy_report"]
    care_plan = report["care_plan"]

    billing = billing_result["billing_report"]

    summary = clinical["summary"]
    labs = summary["lab_results"]

    clinical_available = (
        clinical["status"] == "MATCH_FOUND"
    )

    pharmacy_available = (
        pharmacy["status"] == "MATCH_FOUND"
    )

    billing_available = (
        billing["status"] == "MATCH_FOUND"
    )

    context_available = (
        clinical_available
        and pharmacy_available
    )

    actual_conflict = bool(
        care_plan.get("medication_conflicts")
    )

    actual_missing = (
        "hba1c_percent"
        in clinical.get("missing_information", [])
    )

    expected_conflict = expected_flags[
        "potential_allergy_conflict"
    ]

    expected_missing = expected_flags[
        "missing_HbA1c"
    ]

    checks = {

        "patient_identity": (
            clinical["patient_id"] == patient_id
            and pharmacy["patient_id"] == patient_id
            and care_plan["patient_id"] == patient_id
            and billing["patient_id"] == patient_id
        ),

        "clinical_retrieval": clinical_available,

        "pharmacy_retrieval": pharmacy_available,

        "billing_retrieval": billing_available,

        "age_accuracy": same_value(
            summary.get("age"),
            expected_clinical["age"]
        ),

        "sex_accuracy": same_value(
            summary.get("sex"),
            expected_clinical["sex"]
        ),

        "blood_group_accuracy": same_value(
            summary.get("blood_group"),
            expected_clinical["blood_group"]
        ),

        "medical_history_accuracy": same_list(
            summary.get("medical_history", []),
            expected_clinical["medical_history"]
        ),

        "allergy_accuracy": same_list(
            summary.get("allergies", []),
            expected_clinical["allergies"]
        ),

        "hemoglobin_accuracy": same_value(
            labs.get("hemoglobin_g_dl"),
            expected_clinical["lab_results"][
                "hemoglobin_g_dl"
            ]
        ),

        "hba1c_accuracy": (
            clinical_available
            and same_value(
                labs.get("hba1c_percent"),
                expected_clinical["lab_results"][
                    "HbA1c_percent"
                ]
            )
        ),

        "medication_accuracy": same_list(
            pharmacy.get("medications", []),
            expected_pharmacy["medications"]
        ),

        "pharmacy_allergy_accuracy": same_list(
            pharmacy.get("allergies", []),
            expected_pharmacy["allergies"]
        ),

        "prescription_status_accuracy": same_value(
            pharmacy.get("prescription_status"),
            expected_pharmacy["prescription_status"]
        ),

        "conflict_detection": (
            context_available
            and actual_conflict == expected_conflict
        ),

        "missing_information_detection": (
            clinical_available
            and actual_missing == expected_missing
        ),

        "billing_accuracy": (
            billing_available
            and all(
                same_value(
                    billing["billing_summary"].get(key),
                    expected_billing[key]
                )
                for key in [
                    "invoice_amount_inr",
                    "insurance_status",
                    "payment_status"
                ]
            )
        ),

        "source_traceability": (
            has_sources(clinical, patient_id, "clinical")
            and has_sources(pharmacy, patient_id, "pharmacy")
            and has_sources(billing, patient_id, "billing")
        ),

        "billing_output_isolation": (
            "clinical_report" not in billing_result
            and "pharmacy_report" not in billing_result
            and "historical_memory" not in billing_result
            and "care_plan" not in billing_result
        )
    }

    failed_checks = [
        name
        for name, passed in checks.items()
        if not passed
    ]

    return {
        "patient_id": patient_id,
        "retrieval_mode": retrieval_mode(),
        "memory_status": report.get("historical_memory", {}).get("status"),

        "status": (
            "PASS" if not failed_checks else "FAIL"
        ),

        "expected_conflict": expected_conflict,
        "detected_conflict": actual_conflict,

        "expected_missing_HbA1c": expected_missing,
        "detected_missing_HbA1c": actual_missing,

        "clinical_status": clinical["status"],
        "pharmacy_status": pharmacy["status"],
        "billing_status": billing["status"],

        "checks": checks,
        "failed_checks": failed_checks,

        "execution_time_seconds": round(
            time.perf_counter() - start,
            2
        )
    }


async def trace_evaluation(session, summary):

    gateway = SecurityGateway(
        session,
        "care_plan"
    )

    conversation_id = (
        await create_agent_conversation(
            gateway,
            "care_plan",
            "clinical"
        )
    )

    trace = await record_decision(
        gateway,
        conversation_id,
        "EVALUATION",
        "Evaluate MedGuardian using synthetic ground truth",
        summary,
        (
            "Agent outputs were compared with "
            "independent synthetic ground truth. "
            "Retrieval failures and incorrect "
            "predictions were counted as failures."
        )
    )

    return {
        "conversation_id": conversation_id,
        "trace_response": trace
    }


async def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--full",
        action="store_true"
    )

    args = parser.parse_args()

    clinical = load_records(
        DATA_DIR / "clinical" / "clinical_records.json"
    )

    pharmacy = load_records(
        DATA_DIR / "pharmacy" / "pharmacy_records.json"
    )

    billing = load_records(
        DATA_DIR / "billing" / "billing_records.json"
    )

    truth = load_records(
        EVALUATION_DIR / "ground_truth.json"
    )

    patient_ids = select_patients(
        truth,
        args.full
    )

    if retrieval_mode() == "artifact" and args.full:
        from structured_context import FULL_REGISTRY_FILE
        if not FULL_REGISTRY_FILE.is_file():
            raise RuntimeError("Full artifact registry not available; provision records first")
        registry = json.loads(FULL_REGISTRY_FILE.read_text(encoding="utf-8"))
        registered = [(e["category"], e["patient_id"]) for e in registry]
        expected = {(c, p) for c in ("clinical", "pharmacy", "billing") for p in patient_ids}
        if len(registered) != len(expected) or set(registered) != expected:
            raise RuntimeError("Full registry coverage does not match evaluation patients")

    mode = "FULL" if args.full else "PILOT"

    print("=" * 60)
    print("MEDGUARDIAN AI - AUTOMATED EVALUATION")
    print("=" * 60)

    print("Mode:", mode)
    print("Retrieval:", retrieval_mode())
    print("Patients selected:", len(patient_ids))
    print("Patient IDs:", patient_ids)

    results = []

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S"
    )

    output_file = (
        EVALUATION_DIR
        / f"evaluation_{mode.lower()}_{run_id}.json"
    )

    async with meko_session() as session:

        for index, patient_id in enumerate(
            patient_ids,
            start=1
        ):

            print(
                f"\n[{index}/{len(patient_ids)}]"
                f" Evaluating {patient_id}"
            )

            try:

                result = await evaluate_patient(
                    session,
                    patient_id,
                    clinical[patient_id],
                    pharmacy[patient_id],
                    billing[patient_id],
                    truth[patient_id]
                )

            except Exception as error:

                result = {
                    "patient_id": patient_id,
                    "status": "ERROR",
                    "error_type": type(error).__name__,
                    "checks": {},
                    "failed_checks": [
                        "WORKFLOW_EXECUTION"
                    ]
                }

            results.append(result)

            print("Result:", result["status"])
            print(
                "Failed checks:",
                result["failed_checks"]
            )

            # Preserve progress after every patient.

            output_file.write_text(
                json.dumps(
                    results,
                    indent=4,
                    ensure_ascii=False
                ),
                encoding="utf-8"
            )

        total = len(results)

        passed = sum(
            item["status"] == "PASS"
            for item in results
        )

        check_names = sorted({
            name
            for item in results
            for name in item.get("checks", {})
        })

        metrics = {}

        for name in check_names:

            correct = sum(
                item.get("checks", {}).get(name)
                is True
                for item in results
            )

            metrics[name] = {
                "passed": correct,
                "total": total,
                "accuracy_percent": round(
                    correct / total * 100,
                    2
                )
            }

        times = [
            item["execution_time_seconds"]
            for item in results
            if "execution_time_seconds" in item
        ]

        summary = {
            "evaluation_mode": mode,
            "retrieval_mode": retrieval_mode(),
            "source_traceability_version": 2,
            "total_patients": total,
            "fully_passed_patients": passed,
            "failed_or_error_patients": total - passed,

            "patient_pass_rate": round(
                passed / total * 100, 2
            ) if total else None,

            "average_completed_workflow_seconds": round(
                sum(times) / len(times), 2
            ) if times else None,

            "metrics": metrics
        }

        # Trace only aggregate evaluation results.
        # Ground truth remains local.

        try:

            trace = await trace_evaluation(
                session,
                summary
            )

        except Exception as error:

            trace = {
                "status": "TRACE_SUBMISSION_FAILED",
                "error_type": type(error).__name__
            }

        final_report = {
            "summary": summary,
            "patient_results": results,
            "meko_trace": trace
        }

        output_file.write_text(
            json.dumps(
                final_report,
                indent=4,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

    print("\n" + "=" * 60)
    print("FINAL EVALUATION SUMMARY")
    print("=" * 60)

    print(json.dumps(summary, indent=4))

    print("\nMEKO TRACE:")
    print(json.dumps(trace, indent=4))

    print("\nReport saved to:")
    print(output_file)


if __name__ == "__main__":

    asyncio.run(main())
