"""One-time migration of the private local Decision Evolution index into Meko.

Run from the MedGuardian-Public folder. This script reads the original index
and .env by explicit path, never copies either file into GitHub, and refuses
to overwrite a remote registry that already exists.
"""
import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv


def parse_args():
    parser = argparse.ArgumentParser(description="Migrate or verify the private Decision Evolution index in Meko.")
    parser.add_argument("--env-file", required=True, help="Path to the original private MedGuardian-AI .env file")
    parser.add_argument("--index-file", required=True, help="Path to the original private decision_evolution_index.json")
    parser.add_argument("--verify-only", action="store_true", help="Only verify an existing remote registry; do not upload")
    return parser.parse_args()


async def run(env_file, index_file, verify_only=False):
    env_path = Path(env_file).expanduser().resolve()
    index_path = Path(index_file).expanduser().resolve()
    if not env_path.is_file():
        raise FileNotFoundError("The original .env file was not found.")
    if not index_path.is_file():
        raise FileNotFoundError("The original Decision Evolution index was not found.")

    # Load the original credentials into this process only; never print them.
    load_dotenv(env_path, override=True)

    from meko_client import meko_session
    import decision_evolution as de

    local_cases = de.load_local_index(index_path)
    async with meko_session() as session:
        if verify_only:
            state = await de.load_registry_state(session)
            if state is None:
                raise RuntimeError("No discoverable persistent registry was returned by Meko.")
            if state["cases"] != local_cases:
                raise RuntimeError("The remote registry differs from the private local index.")
            result = {
                "status": "VERIFIED",
                "case_count": len(local_cases),
                "registry_version": state["version"]
            }
        else:
            result = await de.migrate_local_index(session, index_path)
            # Verify read-after-write. If Meko search indexing is delayed, do not
            # upload a duplicate: the user can run this script again with --verify-only.
            for attempt in range(5):
                state = await de.load_registry_state(session)
                if state is not None:
                    if state["cases"] != local_cases:
                        raise RuntimeError("Meko returned a registry that differs from the local index.")
                    result["status"] = "VERIFIED"
                    result["registry_version"] = state["version"]
                    break
                if attempt < 4:
                    await asyncio.sleep(2)

    print("Decision Evolution registry migration result")
    print("Status:", result["status"])
    print("Cases preserved:", result["case_count"])
    print("Registry version:", result["registry_version"])
    if result["status"] == "VERIFIED":
        print("Meko returned the same case registry as the private local index.")
    else:
        print("Meko accepted the migration, but the search pointer is not visible yet.")
        print("Do not rerun the upload. Wait briefly, then run this script with --verify-only.")


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(run(args.env_file, args.index_file, args.verify_only))
