
import asyncio
import json

from meko_client import meko_session
from orchestrator import clinical_workflow
from security_gateway import SecurityGateway
from memory_engine import (
    save_verified_decision,
    search_patient_memory,
    verify_memory_artifact
)


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - GOVERNED MEMORY")
    print("=" * 60)

    print("\n1. Record simulated review decision")
    print("2. Recall verified patient decisions")
    print("3. Verify original decision artifact")

    choice = input(
        "\nSelect option: "
    ).strip()

    if choice not in ["1", "2", "3"]:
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
        print("\nConnected to Meko!")

        if choice == "1":

            report = await clinical_workflow(
                session,
                patient_id
            )

            print(json.dumps(
                report["care_plan"],
                indent=4
            ))

            decision = input(
                "\nEnter simulated review decision: "
            ).strip()

            confirm = input(
                "Confirm simulated review? (yes/no): "
            ).strip().lower()

            if confirm != "yes":
                print("Cancelled.")
                return

            result = await save_verified_decision(care_plan_gateway,
                patient_id,
                report,
                decision
            )

        elif choice == "2":

            result = await search_patient_memory(care_plan_gateway,
                patient_id
            )

        else:

            memories = await search_patient_memory(care_plan_gateway,
                patient_id
            )

            if not memories["memories"]:

                print("No verified memory available.")
                return

            result = []

            for memory in memories["memories"]:

                verification = (
                    await verify_memory_artifact(care_plan_gateway,
                        patient_id,
                        memory
                    )
                )

                result.append(verification)

        print("\n" + "=" * 60)
        print("FINAL MEMORY REPORT")
        print("=" * 60)

        print(json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        ))

        print("\nOperation completed.")


if __name__ == "__main__":
    asyncio.run(main())
