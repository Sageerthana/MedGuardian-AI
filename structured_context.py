
import asyncio
import base64
import hashlib
import json
import re

from pathlib import Path

from config import DATAPACKS, ROLE_PERMISSIONS, AGENT_IDS
from meko_client import meko_session

from security_gateway import (
    SecurityGateway,
    write_audit
)

from context_engine import create_agent_conversation
from patient_retrieval import extract_response


BASE_DIR = Path(__file__).resolve().parent

REGISTRY_FILE = (
    BASE_DIR / "evaluation" /
    "artifact_registry_pilot.json"
)

FULL_REGISTRY_FILE = BASE_DIR / "evaluation" / "artifact_registry_full.json"


def active_registry_path():
    # A partially provisioned registry is never used at runtime.
    return FULL_REGISTRY_FILE if FULL_REGISTRY_FILE.is_file() else REGISTRY_FILE


class ArtifactNotRegistered(LookupError):
    pass


PREFIXES = {
    "clinical": "CLN",
    "pharmacy": "PHR",
    "billing": "BIL"
}


REQUIRED_KEYS = {
    "clinical": {"age", "sex", "blood_group", "medical_history", "allergies", "lab_results"},
    "pharmacy": {"medications", "allergies", "prescription_status"},
    "billing": {"invoice_amount_inr", "insurance_status", "payment_status"}
}


def validate_record(record, category, patient_id):
    """Validate structure, not clinical truth. Explicit null values remain missing."""
    if not isinstance(record, dict):
        raise ValueError("Record must be an object")
    if (record.get("patient_id") != patient_id
            or record.get("record_id") != PREFIXES[category] + patient_id[1:]
            or record.get("synthetic") is not True):
        raise ValueError("Invalid patient record identity")
    if not REQUIRED_KEYS[category].issubset(record):
        raise ValueError("Required record keys absent")
    if category == "clinical":
        labs = record["lab_results"]
        if not isinstance(labs, dict) or not {"hemoglobin_g_dl", "HbA1c_percent"}.issubset(labs):
            raise ValueError("Required laboratory keys absent")
    return record


class PatientArtifactGateway:

    def __init__(self, session, role):

        if role not in ROLE_PERMISSIONS:
            raise PermissionError("Unknown role")

        self._session = session
        self._role = role

    def authorize(self, category):

        if category not in ROLE_PERMISSIONS[self._role]:

            write_audit(
                self._role,
                category,
                "artifact_get",
                "DENIED",
                "Patient artifact access forbidden"
            )

            raise PermissionError(
                f"{self._role} cannot access {category}"
            )

    def find_entry(self, patient_id, category):

        registry = json.loads(
            active_registry_path().read_text(
                encoding="utf-8"
            )
        )

        matches = [
            entry for entry in registry
            if entry["patient_id"] == patient_id
            and entry["category"] == category
        ]

        if not matches:
            raise ArtifactNotRegistered("Patient artifact not registered")
        if len(matches) != 1:
            raise ValueError("Duplicate artifact registry entries")

        entry = matches[0]

        expected_record_id = (
            PREFIXES[category] + patient_id[1:]
        )

        if (
            entry["datapack_id"] != DATAPACKS[category]
            or not isinstance(entry.get("artifact_id"), str)
            or not entry["artifact_id"]
            or type(entry.get("size_bytes")) is not int
            or not 0 < entry["size_bytes"] < 1_000_000
            or entry["record_id"] != expected_record_id
            or not re.fullmatch(
                r"[a-f0-9]{64}",
                entry["content_hash"]
            )
        ):

            raise ValueError(
                "Invalid artifact registry entry"
            )

        return entry

    async def retrieve(self, patient_id, category):

        self.authorize(category)

        if not re.fullmatch(r"P\d{3}", patient_id):

            raise ValueError("Invalid patient ID")

        entry = self.find_entry(
            patient_id,
            category
        )

        conversation_gateway = SecurityGateway(
            self._session,
            self._role
        )

        conversation_id = (
            await create_agent_conversation(
                conversation_gateway,
                self._role,
                category
            )
        )

        write_audit(
            self._role,
            category,
            "artifact_get",
            "ALLOWED",
            "Registered patient artifact access"
        )

        try:

            result = await self._session.call_tool(
                "artifact_get",
                arguments={
                    "content_hash":
                        entry["content_hash"],

                    "conversation_id":
                        conversation_id,

                    "datapack_id":
                        DATAPACKS[category],

                    "agent_id":
                        AGENT_IDS[self._role]
                }
            )

            response = extract_response(result)

            if not isinstance(response, dict):

                raise ValueError(
                    "Invalid artifact response"
                )

            encoded = response.get(
                "content_base64"
            )

            if not encoded:

                raise ValueError(
                    "Artifact content missing"
                )

            raw = base64.b64decode(
                encoded,
                validate=True
            )

            actual_hash = hashlib.sha256(
                raw
            ).hexdigest()

            if actual_hash != entry["content_hash"]:

                raise ValueError(
                    "Artifact integrity check failed"
                )

            if len(raw) != entry["size_bytes"]:

                raise ValueError(
                    "Artifact size mismatch"
                )

            payload = json.loads(
                raw.decode("utf-8")
            )

            record = payload["record"]

            checks = {

                "schema_version":
                    payload.get("schema_version") == 1,

                "project":
                    payload.get("project")
                    == "MedGuardian AI",

                "patient_identity":
                    payload.get("patient_id")
                    == patient_id
                    and record.get("patient_id")
                    == patient_id,

                "category_identity":
                    payload.get("category")
                    == category,

                "record_identity":
                    record.get("record_id")
                    == entry["record_id"],

                "synthetic_only":
                    payload.get("synthetic") is True
                    and record.get("synthetic") is True
            }

            if not all(checks.values()):

                raise ValueError(
                    "Patient artifact verification failed"
                )

            validate_record(record, category, patient_id)
            write_audit(self._role, category, "artifact_get", "VERIFIED",
                        "Hash, size, identity and record structure verified")

            return {
                "status": "VERIFIED_ARTIFACT",
                "patient_id": patient_id,
                "category": category,
                "role": self._role,
                "record": record,
                "conversation_id": conversation_id,
                "verification": checks,

                "source": {
                    "source_type": "MEKO_ARTIFACT",
                    "patient_id": patient_id,
                    "category": category,
                    "record_id": entry["record_id"],
                    "conversation_id": conversation_id,
                    "integrity_verified": True,
                    "size_bytes": len(raw),
                    "artifact_id":
                        entry.get("artifact_id"),
                    "content_hash": actual_hash,
                    "datapack_id":
                        DATAPACKS[category],
                    "filename":
                        entry["filename"]
                }
            }

        except Exception as error:

            write_audit(
                self._role,
                category,
                "artifact_get",
                "ERROR",
                type(error).__name__
            )

            raise


async def main():

    print("=" * 60)
    print("GOVERNED PATIENT ARTIFACT TEST")
    print("=" * 60)

    passed = 0

    async with meko_session() as session:

        for patient_id in ["P016", "P077"]:

            for category in [
                "clinical",
                "pharmacy",
                "billing"
            ]:

                gateway = PatientArtifactGateway(
                    session,
                    category
                )

                result = await gateway.retrieve(
                    patient_id,
                    category
                )

                print(
                    patient_id,
                    category,
                    result["status"]
                )

                passed += 1

        print("\nACCESS CONTROL TESTS")

        denied = 0

        forbidden_requests = [
            ("billing", "clinical"),
            ("billing", "pharmacy"),
            ("clinical", "billing"),
            ("pharmacy", "clinical")
        ]

        for role, category in forbidden_requests:

            gateway = PatientArtifactGateway(
                session,
                role
            )

            try:

                await gateway.retrieve(
                    "P016",
                    category
                )

                print(
                    role,
                    "->",
                    category,
                    "UNEXPECTED ACCESS"
                )

            except PermissionError:

                denied += 1

                print(
                    role,
                    "->",
                    category,
                    "ACCESS DENIED"
                )

    print("\n" + "=" * 60)
    print("GOVERNED ARTIFACT TEST SUMMARY")
    print("=" * 60)

    print("Verified retrievals:", passed, "/ 6")
    print("Forbidden requests blocked:", denied, "/ 4")
    print("Total passed:", passed + denied, "/ 10")


if __name__ == "__main__":
    asyncio.run(main())
