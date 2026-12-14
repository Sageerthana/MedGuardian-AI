
import json

from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from config import DATAPACKS, AGENT_IDS


BASE_DIR = Path(__file__).resolve().parent

AUDIT_DIR = BASE_DIR / "evaluation"
AUDIT_DIR.mkdir(exist_ok=True)

AUDIT_FILE = AUDIT_DIR / "security_audit.jsonl"


READ_TOOLS = {
    "conversation_create",
    "conversation_get",
    "knowledgebase_search"
}

REVIEW_TOOLS = READ_TOOLS | {
    "memory_search",
    "memory_get_by_id",
    "memory_add",
    "artifact_put",
    "artifact_get",
    "conversation_add_message",
    "context_search"
}


ACCESS_POLICY = {
    "clinical": {
        "clinical": READ_TOOLS
    },

    "pharmacy": {
        "pharmacy": READ_TOOLS
    },

    "care_plan": {
        "clinical": REVIEW_TOOLS,
        "pharmacy": READ_TOOLS
    },

    "billing": {
        "billing": READ_TOOLS
    }
}


def write_audit(
    role,
    datapack,
    tool_name,
    status,
    reason
):

    event = {
        "event_id": str(uuid4()),
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "role": role,
        "datapack": datapack,
        "tool": tool_name,
        "status": status,
        "reason": reason
    }

    with open(
        AUDIT_FILE,
        "a",
        encoding="utf-8"
    ) as file:

        file.write(
            json.dumps(event) + "\n"
        )

    return event


def authorize(role, datapack, tool_name):

    if role not in ACCESS_POLICY:

        return False, "Unknown role"

    if datapack not in ACCESS_POLICY[role]:

        return False, "Datapack access forbidden"

    if tool_name not in ACCESS_POLICY[role][datapack]:

        return False, "Tool access forbidden"

    return True, "Permission granted"


class SecurityGateway:

    def __init__(self, session, role):

        if role not in ACCESS_POLICY:

            raise PermissionError("Unknown role")

        self._session = session
        self._role = role


    @property
    def role(self):
        return self._role

    async def retrieve_patient_artifact(self, patient_id, category):
        # Deliberately accept patient/category only, never a caller-supplied hash,
        # agent ID or conversation ID. Keep generic artifact_get permissions unchanged.
        from structured_context import PatientArtifactGateway
        return await PatientArtifactGateway(self._session, self._role).retrieve(
            patient_id, category
        )

    async def call_tool(
        self,
        tool_name,
        arguments=None
    ):

        arguments = dict(arguments or {})

        datapack_id = arguments.get(
            "datapack_id"
        )

        datapack = next(
            (
                name
                for name, identifier
                in DATAPACKS.items()
                if identifier == datapack_id
            ),
            None
        )

        if datapack is None:

            write_audit(
                self._role,
                "unknown",
                tool_name,
                "DENIED",
                "Missing or unknown datapack"
            )

            raise PermissionError(
                "Explicit valid datapack required"
            )

        allowed, reason = authorize(
            self._role,
            datapack,
            tool_name
        )

        if not allowed:

            write_audit(
                self._role,
                datapack,
                tool_name,
                "DENIED",
                reason
            )

            raise PermissionError(reason)

        expected_agent = AGENT_IDS[self._role]

        supplied_agent = arguments.get(
            "agent_id"
        )

        if supplied_agent not in (
            None,
            expected_agent
        ):

            write_audit(
                self._role,
                datapack,
                tool_name,
                "DENIED",
                "Agent identity mismatch"
            )

            raise PermissionError(
                "Agent identity mismatch"
            )

        arguments["agent_id"] = expected_agent

        write_audit(
            self._role,
            datapack,
            tool_name,
            "ALLOWED",
            reason
        )

        try:

            return await self._session.call_tool(
                tool_name,
                arguments=arguments
            )

        except Exception:

            write_audit(
                self._role,
                datapack,
                tool_name,
                "ERROR",
                "Upstream request failed"
            )

            raise
