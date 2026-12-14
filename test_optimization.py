
import asyncio
import json

from datetime import datetime, timezone

from meko_client import meko_session

from evaluate_system import (
    load_records,
    evaluate_patient,
    DATA_DIR,
    EVALUATION_DIR
)


PATIENT_IDS = [
    "P002",
    "P003",
    "P010",
    "P014",
    "P016",
    "P021",
    "P077"
]


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - OPTIMIZATION TEST")
    print("=" * 60)

    clinical = load_records(
        DATA_DIR / "clinical" /
        "clinical_records.json"
    )

    pharmacy = load_records(
        DATA_DIR / "pharmacy" /
        "pharmacy_records.json"
    )

    billing = load_records(
        DATA_DIR / "billing" /
        "billing_records.json"
    )

    truth = load_records(
        EVALUATION_DIR / "ground_truth.json"
    )

    results = []

    output_file = EVALUATION_DIR / (
        "optimization_test_"
        + datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S"
        )
        + ".json"
    )

    async with meko_session() as session:

        for index, patient_id in enumerate(
            PATIENT_IDS,
            start=1
        ):

            print("\n" + "=" * 60)

            print(
                f"[{index}/{len(PATIENT_IDS)}] "
                f"Testing {patient_id}"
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
                    "error_type":
                        type(error).__name__,
                    "failed_checks": [
                        "WORKFLOW_EXECUTION"
                    ],
                    "checks": {}
                }

            results.append(result)

            print("\nPATIENT RESULT:")

            print(json.dumps(
                result,
                indent=4
            ))

            output_file.write_text(
                json.dumps(
                    results,
                    indent=4
                ),
                encoding="utf-8"
            )

    passed = sum(
        item["status"] == "PASS"
        for item in results
    )

    total = len(results)

    print("\n" + "=" * 60)
    print("OPTIMIZATION TEST SUMMARY")
    print("=" * 60)

    for result in results:

        print(
            result["patient_id"],
            ":",
            result["status"]
        )

        if result["failed_checks"]:

            print(
                "Failed checks:",
                result["failed_checks"]
            )

    print("\nTotal patients:", total)

    print("Passed:", passed)

    print("Failed:", total - passed)

    print(
        "Pass rate:",
        f"{passed / total * 100:.2f}%"
    )

    print("\nReport saved to:")
    print(output_file)


if __name__ == "__main__":

    asyncio.run(main())
