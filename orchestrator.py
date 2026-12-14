
import asyncio
import json
import re
import time

from meko_client import meko_session

from agents.clinical_agent import run_clinical_agent
from agents.pharmacy_agent import run_pharmacy_agent
from agents.care_plan_agent import run_care_plan_agent
from agents.billing_agent import run_billing_agent

from memory_engine import recall_verified_history

from security_gateway import SecurityGateway


async def clinical_workflow(session, patient_id):

    # Assign fixed roles inside the trusted orchestrator

    clinical_gateway = SecurityGateway(
        session,
        "clinical"
    )

    pharmacy_gateway = SecurityGateway(
        session,
        "pharmacy"
    )

    care_plan_gateway = SecurityGateway(
        session,
        "care_plan"
    )

    print("\n[1/4] Clinical Agent activated...")

    clinical_report = await run_clinical_agent(
        clinical_gateway,
        patient_id
    )

    print("[2/4] Pharmacy Agent activated...")

    pharmacy_report = await run_pharmacy_agent(
        pharmacy_gateway,
        patient_id
    )

    print("[3/4] Care Plan Agent coordinating findings...")

    care_plan = run_care_plan_agent(
        patient_id,
        clinical_report,
        pharmacy_report
    )

    print("[4/4] Recalling verified historical decisions...")

    try:

        memory_history = await recall_verified_history(
            care_plan_gateway,
            patient_id
        )

    except Exception as error:

        memory_history = {
            "status": "MEMORY_RETRIEVAL_FAILED",
            "error_type": type(error).__name__,
            "history": []
        }

    return {
        "workflow": "CLINICAL_REVIEW",
        "patient_id": patient_id,

        "clinical_report": clinical_report,

        "pharmacy_report": pharmacy_report,

        "care_plan": care_plan,

        "historical_memory": memory_history,

        "governance": {
            "security_gateway": "ENABLED",
            "enforcement": "APPLICATION_LEVEL",
            "active_roles": [
                "clinical",
                "pharmacy",
                "care_plan"
            ]
        }
    }


async def billing_workflow(session, patient_id):

    print("\nBilling Agent activated...")

    billing_gateway = SecurityGateway(
        session,
        "billing"
    )

    billing_report = await run_billing_agent(
        billing_gateway,
        patient_id
    )

    return {
        "workflow": "BILLING",
        "patient_id": patient_id,

        "billing_report": billing_report,

        "governance": {
            "security_gateway": "ENABLED",
            "enforcement": "APPLICATION_LEVEL",
            "active_roles": ["billing"],
            "allowed_datapacks": ["billing"]
        }
    }


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - GOVERNED MULTI-AGENT SYSTEM")
    print("=" * 60)

    print("\n1. Clinical Review Workflow")
    print("2. Restricted Billing Workflow")

    choice = input(
        "\nSelect workflow: "
    ).strip()

    if choice not in ["1", "2"]:

        print("Invalid workflow")
        return

    patient_id = input(
        "Enter patient ID: "
    ).strip().upper()

    if not re.fullmatch(r"P\d{3}", patient_id):

        print("Invalid patient ID")
        return

    start_time = time.perf_counter()

    async with meko_session() as session:

        print("\nConnected to Meko successfully!")
        print("Security Gateway enabled!")

        if choice == "1":

            report = await clinical_workflow(
                session,
                patient_id
            )

        else:

            report = await billing_workflow(
                session,
                patient_id
            )

    report["execution_time_seconds"] = round(
        time.perf_counter() - start_time,
        2
    )

    print("\n" + "=" * 60)
    print("FINAL MEDGUARDIAN REPORT")
    print("=" * 60)

    print(json.dumps(
        report,
        indent=4,
        ensure_ascii=False
    ))

    print("\nWorkflow completed.")


if __name__ == "__main__":

    asyncio.run(main())
