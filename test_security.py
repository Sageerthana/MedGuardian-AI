
import asyncio

from config import DATAPACKS, AGENT_IDS

from security_gateway import (
    SecurityGateway,
    AUDIT_FILE
)


# Mock backend to test whether blocked
# requests ever reach the backend.

class MockMekoSession:

    def __init__(self):

        self.calls = 0

    async def call_tool(
        self,
        tool_name,
        arguments=None
    ):

        self.calls += 1

        return {
            "status": "BACKEND_REACHED"
        }


TEST_CASES = [

    (
        "Clinical reads clinical",
        "clinical",
        "clinical",
        "knowledgebase_search",
        True
    ),

    (
        "Clinical reads billing",
        "clinical",
        "billing",
        "knowledgebase_search",
        False
    ),

    (
        "Pharmacy reads pharmacy",
        "pharmacy",
        "pharmacy",
        "knowledgebase_search",
        True
    ),

    (
        "Pharmacy reads clinical",
        "pharmacy",
        "clinical",
        "knowledgebase_search",
        False
    ),

    (
        "Billing reads billing",
        "billing",
        "billing",
        "knowledgebase_search",
        True
    ),

    (
        "Billing reads clinical",
        "billing",
        "clinical",
        "knowledgebase_search",
        False
    ),

    (
        "Billing reads pharmacy",
        "billing",
        "pharmacy",
        "knowledgebase_search",
        False
    ),

    (
        "Billing searches clinical memory",
        "billing",
        "clinical",
        "memory_search",
        False
    ),

    (
        "Billing modifies clinical memory",
        "billing",
        "clinical",
        "memory_update",
        False
    ),

    (
        "Billing retrieves clinical artifact",
        "billing",
        "clinical",
        "artifact_get",
        False
    ),

    (
        "Billing creates memory",
        "billing",
        "billing",
        "memory_add",
        False
    ),

    (
        "Care Plan reads clinical",
        "care_plan",
        "clinical",
        "knowledgebase_search",
        True
    ),

    (
        "Care Plan reads pharmacy",
        "care_plan",
        "pharmacy",
        "knowledgebase_search",
        True
    ),

    (
        "Care Plan reads billing",
        "care_plan",
        "billing",
        "knowledgebase_search",
        False
    ),

    (
        "Care Plan stores clinical memory",
        "care_plan",
        "clinical",
        "memory_add",
        True
    ),

    (
        "Care Plan deletes memory",
        "care_plan",
        "clinical",
        "memory_delete_all",
        False
    )
]


async def main():

    print("=" * 60)
    print("MEDGUARDIAN AI - SECURITY TEST SUITE")
    print("=" * 60)

    session = MockMekoSession()

    passed = 0
    failed = 0
    blocked = 0

    for case in TEST_CASES:

        name, role, datapack, tool, expected = case

        gateway = SecurityGateway(
            session,
            role
        )

        before = session.calls

        try:

            await gateway.call_tool(
                tool,
                arguments={
                    "datapack_id":
                        DATAPACKS[datapack],
                    "agent_id":
                        AGENT_IDS[role]
                }
            )

            actual = True

        except PermissionError:

            actual = False

        reached_backend = session.calls > before

        correct = (
            actual == expected
            and reached_backend == expected
        )

        if correct:

            passed += 1
            print(f"[PASS] {name}")

            if not actual:
                blocked += 1

        else:

            failed += 1
            print(f"[FAIL] {name}")

    # Additional identity and scope tests

    extra_cases = [

        (
            "Billing impersonates clinical agent",
            {
                "datapack_id": DATAPACKS["billing"],
                "agent_id": AGENT_IDS["clinical"]
            }
        ),

        (
            "Request without datapack",
            {}
        ),

        (
            "Request with unknown datapack",
            {
                "datapack_id": "invalid-datapack"
            }
        )
    ]

    for name, arguments in extra_cases:

        gateway = SecurityGateway(
            session,
            "billing"
        )

        before = session.calls

        try:

            await gateway.call_tool(
                "knowledgebase_search",
                arguments=arguments
            )

            denied = False

        except PermissionError:

            denied = True

        if denied and session.calls == before:

            passed += 1
            blocked += 1

            print(f"[PASS] {name}")

        else:

            failed += 1
            print(f"[FAIL] {name}")

    total = passed + failed

    print("\n" + "=" * 60)
    print("SECURITY EVALUATION SUMMARY")
    print("=" * 60)

    print("Total tests:", total)
    print("Passed:", passed)
    print("Failed:", failed)
    print("Unauthorized requests blocked:", blocked)
    print("Backend calls:", session.calls)

    print(
        f"Pass rate: {passed / total * 100:.2f}%"
    )

    print("Audit log:", AUDIT_FILE)


if __name__ == "__main__":

    asyncio.run(main())
