
import os
from pathlib import Path
from contextlib import asynccontextmanager

import httpx2
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


# Load configuration
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MEKO_API_KEY = os.getenv("MEKO_API_KEY")
MEKO_MCP_URL = os.getenv("MEKO_MCP_URL")


@asynccontextmanager
async def meko_session():

    if not MEKO_API_KEY or not MEKO_MCP_URL:
        raise ValueError(
            "Missing Meko configuration in .env"
        )

    headers = {
        "Authorization": f"Bearer {MEKO_API_KEY}",
        "User-Agent": "MedGuardian-AI/1.0"
    }

    async with httpx2.AsyncClient(
        headers=headers,
        timeout=60.0
    ) as http_client:

        async with streamable_http_client(
            MEKO_MCP_URL,
            http_client=http_client
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                await session.initialize()

                yield session
