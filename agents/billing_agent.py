
from context_engine import get_patient_context

from agents.utils import (
    extract_fields,
    get_sources
)


async def run_billing_agent(session, patient_id):

    context = await get_patient_context(
        session,
        role="billing",
        datapack="billing",
        patient_id=patient_id
    )

    fields = extract_fields(context)

    return {
        "agent": "Billing Agent",
        "patient_id": patient_id,
        "status": context["status"],

        "billing_summary": {
            "invoice_amount_inr":
                fields.get("invoice_amount_inr"),

            "insurance_status":
                fields.get("insurance_status"),

            "payment_status":
                fields.get("payment_status")
        },

        "conversation_id":
            context.get("conversation_id"),

        "sources": get_sources(context)
    }
