
import asyncio
import json

from meko_client import meko_session

from patient_retrieval import (
    create_conversation,
    extract_response
)


async def main():

    print("=" * 55)
    print("MEDGUARDIAN AI - DATAPACK DISCOVERY")
    print("=" * 55)

    try:

        async with meko_session() as session:

            print("\nConnected to Meko!")

            # Create a conversation for tool execution
            conversation_id = await create_conversation(
                session
            )

            # Retrieve MedGuardian datapacks
            result = await session.call_tool(
                "datapack_list",
                arguments={
                    "query": "medguardian",
                    "conversation_id": conversation_id,
                    "limit": 10
                }
            )

            data = extract_response(result)

            print("\nAVAILABLE DATAPACKS:")
            print("=" * 55)

            print(json.dumps(
                data,
                indent=4,
                ensure_ascii=False
            ))

            print("\nDatapack discovery completed!")

    except Exception as error:

        print("Operation failed:", type(error).__name__)


if __name__ == "__main__":
    asyncio.run(main())
