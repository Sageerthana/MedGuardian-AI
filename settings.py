"""Read MedGuardian settings from environment variables or Streamlit secrets.

Local development continues to use .env via load_dotenv in the caller.
On Streamlit Community Cloud, configure the same keys in the app's Secrets panel.
"""
import os


def get_setting(name, default=None):
    value = os.getenv(name)
    if value is not None and str(value).strip():
        return str(value).strip()

    try:
        import streamlit as st
        value = st.secrets.get(name, default)
        if value is not None and str(value).strip():
            return str(value).strip()
    except Exception:
        # Streamlit may not be running, or no secrets file may be configured.
        pass

    return default
