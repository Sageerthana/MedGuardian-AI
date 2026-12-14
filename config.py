
import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")

DATAPACKS = {
    "clinical": os.getenv("MEKO_CLINICAL_DATAPACK_ID") or "unconfigured-clinical",
    "pharmacy": os.getenv("MEKO_PHARMACY_DATAPACK_ID") or "unconfigured-pharmacy",
    "billing": os.getenv("MEKO_BILLING_DATAPACK_ID") or "unconfigured-billing",
}


ROLE_PERMISSIONS = {
    "clinical": ["clinical"],
    "pharmacy": ["pharmacy"],
    "care_plan": ["clinical", "pharmacy"],
    "billing": ["billing"]
}


AGENT_IDS = {
    "clinical": "medguardian:clinical",
    "pharmacy": "medguardian:pharmacy",
    "care_plan": "medguardian:care_plan",
    "billing": "medguardian:billing"
}


SEARCH_QUERIES = {
    "clinical": [
    "Patient {patient_id} CLN{number}",
    "Patient {patient_id}",
    "Patient {patient_id} Lab Results",
    "CLN{number}_{patient_id}.md",
    "CLN{number}",
    "{patient_id} CLN{number}",
    "{patient_id}",
    "Patient Id: {patient_id}",
    "{patient_id} HbA1c_percent hemoglobin_g_dl",
    "Patient {patient_id} Medical History",
    "{patient_id} Age Sex Blood Group"
],

    
    "pharmacy": [

        "{patient_id}",
        "PHR{number}",

        "Retrieve patient {patient_id} medications, "
        "allergies and prescription status.",

        "Patient {patient_id}",
        "{patient_id} PHR{number}",
        "Patient Id: {patient_id}",
        "Record Id: PHR{number}",
        "Patient {patient_id} Medications",
        "Pharmacy Records Patient {patient_id}"
    ],

    "billing": [

        "{patient_id}",
        "BIL{number}",

        # Successful alternative queries
        "{patient_id} BIL{number}",
        "Patient {patient_id}",

        # Additional fallbacks
        "Patient Id: {patient_id}",
        "Record Id: BIL{number}",
        "Billing Records Patient {patient_id}"
    ]
}
