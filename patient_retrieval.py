
import asyncio
import json
import traceback

from meko_client import meko_session, MEKO_API_KEY


from config import DATAPACKS
CLINICAL_DATAPACK_ID = DATAPACKS["clinical"]

AGENT_ID = "medguardian:clinical"


# Extract the actual data from Meko's response
def extract_response(result):

    response = result.model_dump(
        mode="json",
        by_alias=True
    )

    if response.get("isError"):
        raise RuntimeError(str(response))

    structured = response.get("structuredContent")

    if isinstance(structured, dict):
        data = structured.get("result", structured)
    else:
        content = response.get("content", [])

        if not content:
            raise RuntimeError("Empty Meko response")

        data = content[0].get("text", content)

    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            pass

    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(json.dumps(data))

    return data


# Create a stored conversation
async def create_conversation(session):

    result = await session.call_tool(
        "conversation_create",
        arguments={
            "agent_id": AGENT_ID,
            "title": "MedGuardian Patient Retrieval",
            "datapack_id": CLINICAL_DATAPACK_ID
        }
    )

    data = extract_response(result)

    print("\nCONVERSATION RESPONSE:")
    print(json.dumps(data, indent=4))

    if not isinstance(data, dict):
        raise RuntimeError(
            "Unexpected conversation response format"
        )

    conversation_id = (
        data.get("id") or data.get("conversation_id")
    )

    if not conversation_id:
        raise RuntimeError(
            "Conversation ID not found in response"
        )

    return conversation_id


# Retrieve patient records
async def retrieve_patient(
    session,
    patient_id,
    conversation_id
):

    result = await session.call_tool(
        "knowledgebase_search",
        arguments={
            "query": (
                f"Find clinical record for exact patient ID "
                f"{patient_id}. Retrieve demographics, "
                f"medical history, allergies and lab results."
            ),
            "conversation_id": conversation_id,
            "datapack_id": CLINICAL_DATAPACK_ID,
            "agent_id": AGENT_ID,
            "limit": 5
        }
    )

    return extract_response(result)


# Main application
async def main():

    print("=" * 55)
    print("MEDGUARDIAN AI - PATIENT RETRIEVAL")
    print("=" * 55)

    patient_id = input(
        "Enter patient ID (example P010): "
    ).strip().upper()

    if not patient_id:
        print("Patient ID is required.")
        return

    try:

        async with meko_session() as session:

            print("\nConnected to Meko successfully!")

            conversation_id = await create_conversation(
                session
            )

            print("\nConversation created successfully!")
            print("Conversation ID:", conversation_id)

            print("\nSearching for patient:", patient_id)

            patient_data = await retrieve_patient(
                session,
                patient_id,
                conversation_id
            )

            print("\n" + "=" * 55)
            print("RETRIEVED SEARCH RESULTS")
            print("=" * 55)

            print(json.dumps(
                patient_data,
                indent=4,
                ensure_ascii=False
            ))

            print("\nSearch completed.")

    except Exception:

        details = traceback.format_exc()

        if MEKO_API_KEY:
            details = details.replace(
                MEKO_API_KEY,
                "[REDACTED]"
            )

        print("\nERROR:")
        print(details)


if __name__ == "__main__":
    asyncio.run(main())
