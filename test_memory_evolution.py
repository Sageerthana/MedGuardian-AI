
import asyncio
import json

from meko_client import meko_session
from security_gateway import SecurityGateway
from memory_engine import recall_verified_history

from memory_evolution import revise_review_decision


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - MEMORY EVOLUTION")
    print("=" * 60)

    print("\n1. View verified decision history")
    print("2. Record a review revision")

    choice = input(
        "\nSelect option: "
    ).strip()

    if choice not in ["1", "2"]:
        print("Invalid option")
        return

    patient_id = input(
        "Enter patient ID: "
    ).strip().upper()

    async with meko_session() as session:
        care_plan_gateway = SecurityGateway(
            session,
            "care_plan"
        )
        history_report = await recall_verified_history(care_plan_gateway,
            patient_id
        )

        print("\nVERIFIED DECISION HISTORY:")

        print(json.dumps(
            history_report,
            indent=4,
            ensure_ascii=False
        ))

        if choice == "1":
            return

        history = history_report["history"]

        if not history:
            print("No verified decision available.")
            return

        print("\nAVAILABLE DECISIONS:")

        for index, decision in enumerate(
            history, start=1
        ):

            print(
                f"{index}. "
                f"{decision['decision_id']}"
            )

        selected = input(
            "\nSelect decision to revise: "
        ).strip()

        if not selected.isdigit():
            print("Invalid selection.")
            return

        index = int(selected) - 1

        if not 0 <= index < len(history):
            print("Invalid selection.")
            return

        previous = history[index]

        revised_decision = input(
            "\nEnter revised simulated decision: "
        ).strip()

        reason = input(
            "Enter revision reason: "
        ).strip()

        confirmation = input(
            "Confirm simulated revision? (yes/no): "
        ).strip().lower()

        if confirmation != "yes":
            print("Revision cancelled.")
            return

        result = await revise_review_decision(care_plan_gateway,
            patient_id,
            previous["decision_id"],
            revised_decision,
            reason
        )

        print("\nREVISION RESULT:")

        print(json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        ))


if __name__ == "__main__":
    asyncio.run(main())
