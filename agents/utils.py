
import re
import json


FIELD_NAMES = [
    "Patient Id",
    "Record Id",
    "Name",
    "Age",
    "Sex",
    "Blood Group",
    "Medical History",
    "Allergies",
    "hemoglobin_g_dl",
    "HbA1c_percent",
    "Medications",
    "Prescription Status",
    "Invoice Amount Inr",
    "Insurance Status",
    "Payment Status",
    "Synthetic"
]


def normalize_key(key):

    return key.strip().lower().replace(" ", "_")


def extract_fields(context):

    fields = {}
    conflicts = set()

    def store(key, value):

        if key in conflicts:
            return

        if key in fields and fields[key] != value:
            conflicts.add(key)
            fields[key] = None
        else:
            fields[key] = value

    pattern = re.compile(
        r"(" +
        "|".join(re.escape(f) for f in FIELD_NAMES) +
        r")\s*:",
        re.IGNORECASE
    )

    for record in context.get("records", []):

        text = record.get("content", "")

        # Handle JSON records
        try:

            data = json.loads(text)

            if isinstance(data, dict):

                for key, value in data.items():

                    if key in ("demographics", "lab_results"):
                        if isinstance(value, dict):
                            for k, v in value.items():
                                store(normalize_key(k), v)

                    else:
                        store(normalize_key(key), value)

                continue

        except json.JSONDecodeError:
            pass

        # Handle Markdown chunks
        matches = list(pattern.finditer(text))

        for i, match in enumerate(matches):

            key = normalize_key(match.group(1))

            start = match.end()

            end = (
                matches[i + 1].start()
                if i + 1 < len(matches)
                else len(text)
            )

            value = text[start:end].strip()

            store(key, value)

    return fields


def is_missing(value):

    if value is None:
        return True

    return str(value).strip().lower() in [
        "",
        "none",
        "null",
        "not documented",
        "unknown",
        "n/a"
    ]


def as_list(value):

    if is_missing(value):
        return []

    if isinstance(value, list):

        return [
            str(item.get("substance", ""))
            if isinstance(item, dict)
            else str(item)
            for item in value
        ]

    return [
        item.strip()
        for item in str(value).split(",")
        if item.strip()
    ]


def get_sources(context):
    sources = []
    for record in context.get("records", []):
        source = record.get("source")
        if isinstance(source, dict) and source.get("source_type") == "MEKO_ARTIFACT":
            sources.append(dict(source))
        else:
            sources.append({
                "source_type": "MEKO_KNOWLEDGE_CHUNK",
                "chunk_id": record.get("chunk_id"),
                "document_id": record.get("document_id")
            })
    return sources
