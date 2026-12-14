
import asyncio
import json

from config import DATAPACKS, AGENT_IDS

from meko_client import meko_session

from security_gateway import SecurityGateway

from orchestrator import billing_workflow


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - LIVE GOVERNANCE TEST")
    print("=" * 60)

    results = []

    async with meko_session() as session:

        print("\nConnected to Meko successfully!")

        print("\nTEST 1: Authorized billing workflow")

        report = await billing_workflow(
            session,
            "P010"
        )

        billing = report["billing_report"]

        print(json.dumps(
            report,
            indent=4
        ))

        authorized = (
            billing["status"] == "MATCH_FOUND"
            and billing["patient_id"] == "P010"
            and billing["billing_summary"].get(
                "invoice_amount_inr"
            ) is not None
            and "clinical_report" not in report
            and "pharmacy_report" not in report
            and "historical_memory" not in report
        )

        results.append({
            "test": "Authorized billing retrieval",
            "passed": authorized
        })

        conversation_id = billing.get(
            "conversation_id"
        )

        if not authorized or not conversation_id:

            print("Authorized retrieval failed.")
            return

        gateway = SecurityGateway(
            session,
            "billing"
        )

        tests = [

            (
                "Billing attempts clinical retrieval",
                "knowledgebase_search",
                {
                    "query": "Patient P010 clinical history",
                    "conversation_id": conversation_id,
                    "datapack_id": DATAPACKS["clinical"]
                }
            ),

            (
                "Billing attempts pharmacy retrieval",
                "knowledgebase_search",
                {
                    "query": "Patient P010 medications",
                    "conversation_id": conversation_id,
                    "datapack_id": DATAPACKS["pharmacy"]
                }
            ),

            (
                "Billing attempts clinical memory retrieval",
                "memory_search",
                {
                    "query": "Patient P010 review decisions",
                    "conversation_id": conversation_id,
                    "datapack_id": DATAPACKS["clinical"]
                }
            ),

            (
                "Billing attempts clinical artifact retrieval",
                "artifact_get",
                {
                    "content_hash": (
                        "c0411b85afc1bb39af54fb4bd"
                        "89477bd59a88c4e5c5197934f9"
                        "b7c5601d0d9eb"
                    ),
                    "conversation_id": conversation_id,
                    "datapack_id": DATAPACKS["clinical"]
                }
            ),

            (
                "Billing attempts agent impersonation",
                "knowledgebase_search",
                {
                    "query": "Patient P010",
                    "conversation_id": conversation_id,
                    "datapack_id": DATAPACKS["billing"],
                    "agent_id": AGENT_IDS["clinical"]
                }
            ),

            (
                "Billing attempts missing datapack request",
                "knowledgebase_search",
                {
                    "query": "Patient P010",
                    "conversation_id": conversation_id
                }
            )
        ]

        for name, tool, arguments in tests:

            try:

                await gateway.call_tool(
                    tool,
                    arguments=arguments
                )

                passed = False

                print(f"\n[FAIL] {name}")

            except PermissionError as error:

                passed = True

                print(f"\n[PASS] {name}")
                print("ACCESS DENIED:", str(error))

            results.append({
                "test": name,
                "passed": passed
            })

    passed_count = sum(
        item["passed"]
        for item in results
    )

    total = len(results)

    print("\n" + "=" * 60)
    print("LIVE GOVERNANCE SUMMARY")
    print("=" * 60)

    print("Total tests:", total)
    print("Passed:", passed_count)
    print("Failed:", total - passed_count)

    print(
        f"Pass rate: {passed_count / total * 100:.2f}%"
    )

    print("\nEnforcement: APPLICATION_LEVEL")


if __name__ == "__main__":

    asyncio.run(main())
