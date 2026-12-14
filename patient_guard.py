
import asyncio
import json
import re

from meko_client import meko_session

from patient_retrieval import (
    create_conversation,
    retrieve_patient
)


# Identify the patient associated with a chunk
def identify_patient(chunk_text):

    # Handle Markdown records
    first_line = chunk_text.splitlines()[0] if chunk_text else ""

    if first_line.startswith("Section:"):

        matches = re.findall(
            r"\bPatient\s+(P\d{3})\b",
            first_line
        )

        if len(set(matches)) != 1:
            return None

        patient_id = matches[0]

        # Reject chunks containing another patient ID
        all_ids = set(re.findall(
            r"\bP\d{3}\b",
            chunk_text
        ))

        if all_ids != {patient_id}:
            return None

        return patient_id

    # Handle JSON records such as P001
    try:
        record = json.loads(chunk_text)

        if isinstance(record, dict):

            patient_id = record.get("patient_id")

            all_ids = set(re.findall(
                r"\bP\d{3}\b",
                chunk_text
            ))

            if patient_id and all_ids == {patient_id}:
                return patient_id

    except json.JSONDecodeError:
        pass

    return None


# Accept only exact patient matches
def filter_patient_records(search_response, patient_id):

    results = search_response.get("results", [])

    accepted = []
    rejected = 0

    for result in results:

        chunk_text = result.get("chunk_text", "")

        detected_id = identify_patient(chunk_text)

        if detected_id == patient_id:

            accepted.append({
                "patient_id": detected_id,
                "chunk_id": result.get("id"),
                "document_id": result.get("document_id"),
                "content": chunk_text
            })

        else:
            rejected += 1

    return {
        "patient_id": patient_id,
        "total_retrieved": len(results),
        "accepted_chunks": len(accepted),
        "rejected_chunks": rejected,
        "status": (
            "MATCH_FOUND"
            if accepted
            else "NO_VERIFIED_RECORD"
        ),
        "records": accepted
    }


# Main application
async def main():

    print("=" * 55)
    print("MEDGUARDIAN AI - PATIENT IDENTITY GUARD")
    print("=" * 55)

    patient_id = input(
        "Enter patient ID: "
    ).strip().upper()

    if not re.fullmatch(r"P\d{3}", patient_id):
        print("Invalid patient ID. Example: P010")
        return

    try:

        async with meko_session() as session:

            print("\nConnected to Meko!")

            conversation_id = await create_conversation(
                session
            )

            print("\nRetrieving patient records...")

            response = await retrieve_patient(
                session,
                patient_id,
                conversation_id
            )

            validated = filter_patient_records(
                response,
                patient_id
            )

            print("\n" + "=" * 55)
            print("PATIENT VALIDATION REPORT")
            print("=" * 55)

            print(json.dumps(
                validated,
                indent=4,
                ensure_ascii=False
            ))

            if not validated["records"]:

                print(
                    "\nNo verified patient record retrieved."
                )

                print(
                    "Agent processing blocked."
                )

            else:

                print(
                    "\nPatient identity filtering completed."
                )

                print(
                    "Matching records available for review."
                )

    except Exception as error:

        print(
            "Operation failed:",
            type(error).__name__
        )


if __name__ == "__main__":
    asyncio.run(main())
