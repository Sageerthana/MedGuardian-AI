import os
from pathlib import Path
from contextlib import asynccontextmanager

import httpx2
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from settings import get_setting


# Local .env is optional; Streamlit Cloud values are read from st.secrets.
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MEKO_API_KEY = os.getenv("MEKO_API_KEY")
MEKO_MCP_URL = os.getenv("MEKO_MCP_URL")


@asynccontextmanager
async def meko_session():
    api_key = get_setting("MEKO_API_KEY")
    mcp_url = get_setting("MEKO_MCP_URL")

    if not api_key or not mcp_url:
        raise ValueError(
            "Missing Meko configuration. Set MEKO_API_KEY and MEKO_MCP_URL "
            "in the local .env file or Streamlit Cloud Secrets."
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "MedGuardian-AI/1.0"
    }

    async with httpx2.AsyncClient(
        headers=headers,
        timeout=60.0
    ) as http_client:
        async with streamable_http_client(
            mcp_url,
            http_client=http_client
        ) as (read_stream, write_stream):
            async with ClientSession(
                read_stream,
                write_stream
            ) as session:
                await session.initialize()
                yield session
