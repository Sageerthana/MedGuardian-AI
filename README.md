# MedGuardian AI

**Remember the decision. Verify the evidence. Recognize the change.**

A governed multi-agent patient context system with evidence-aware evolving memory, built for ContextCon Challenge 06 — Patient Context, Governed. This is a synthetic-data research prototype, not clinical software.

## Problem and contribution

Patient information can change after a review. MedGuardian coordinates role-scoped clinical, pharmacy and billing retrieval, identifies limited medication-allergy conflicts and missing documentation, and preserves evidence-linked decisions. Its Decision Evolution workspace compares successive synthetic P010 snapshots, flags only decisions whose declared inputs changed, records a simulated human review and tests a limited clinical memory handoff. Billing cannot receive that review through the application gateway. The contribution is an engineering combination, not a claim of world-first novelty.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit website] --> GW[Application security gateway]
    GW --> C[Clinical agent]
    GW --> P[Pharmacy agent]
    GW --> B[Billing agent]
    C --> CP[Care-plan agent]
    P --> CP
    C --> AC[Clinical datapack]
    P --> AP[Pharmacy datapack]
    B --> AB[Billing datapack]
    CP --> EV[Evidence-aware review and memory]
    EV --> AC
    GW --> AUD[Local audit log]
    REG[Private reference registries] --> GW
    REG --> EV
```

Meko MCP supplies artifact retrieval/storage, memory search/write and conversation traces; the local registry maps patient IDs to exact content hashes. Retrieval validates bytes, size, identity and structure. Knowledge-base search remains an explicitly selectable legacy mode; there is no silent local-data fallback. Agents are deterministic Python modules, not independently authenticated LLM agents.

## Reported results

| Measure | Observed result |
|---|---:|
| Synthetic benchmark patients (P002–P101) | 100 |
| Registered original patient artifacts | 300 |
| Baseline first run | 30/100 |
| Exact-artifact first run | 99/100 |
| Cumulative after individual P052 retry | 100/100 |
| Artifact integration offline tests | 12/12 |
| Decision Evolution offline tests (persistent registry patch) | 14/14 |
| Live governance tests | 7/7 |
| Governed artifact tests | 10/10 |

P052 returned an MCPError on the first run; its individual retry passed all 19 checks. The cause of the initial error was not established. The source-traceability check changed between versions, so this is not a controlled latency or clinical validation trial. See [evaluation notes](docs/EVALUATION.md) for provenance and limitations.

## Quick start (Windows PowerShell, Python 3.10)

Use a dedicated synthetic-only Meko workspace you control. Do not use another person's key or datapacks.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` privately with your Meko API key, MCP URL and three distinct datapack IDs. Create the clinical, pharmacy and billing datapacks in Meko first. The public export reads these IDs from environment variables; the original local application is unchanged. Do not commit `.env`.

```powershell
$env:MEDGUARDIAN_RETRIEVAL = "artifact"
python test_artifact_integration_offline.py
python test_decision_evolution.py
python provision_artifacts.py
```

The last command validates the local synthetic dataset. If preflight succeeds, the following command writes 300 artifacts to your configured Meko workspace (may consume service quota). Do not run concurrent provisioning processes.

```powershell
python provision_artifacts.py --full
python -m streamlit run app.py
```

Visit the local address printed by Streamlit. The original benchmark reports and saved demonstration cases are private runtime files and are not included in the public export. Analytics can show newly generated reports; the historical comparison is available in the original development environment. To reproduce evaluation in your own workspace, run `python evaluate_system.py --full` after provisioning. Exact prior results are not guaranteed. The export includes the synthetic source data and ground truth only after the owner opts in and the exporter validates their basic structure.

### Streamlit Community Cloud configuration

The app reads configuration from either local environment variables / `.env` or top-level Streamlit Cloud Secrets. Configure these keys in the app's **Settings → Secrets** panel; never put real values in GitHub:

```toml
MEKO_API_KEY = "your-private-key"
MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"
MEKO_CLINICAL_DATAPACK_ID = "your-clinical-datapack-id"
MEKO_PHARMACY_DATAPACK_ID = "your-pharmacy-datapack-id"
MEKO_BILLING_DATAPACK_ID = "your-billing-datapack-id"
MEDGUARDIAN_RETRIEVAL = "artifact"
```

### One-time Decision Evolution history migration

The private `decision_evolution_index.json` is deliberately excluded from GitHub. To restore the original saved cases on a new host, run the migration script once from the `MedGuardian-Public` folder on the original development computer. Point it at the original private `.env` and index:

```powershell
python migrate_evolution_registry.py --env-file "C:\path\to\MedGuardian-AI\.env" --index-file "C:\path\to\MedGuardian-AI\evaluation\decision_evolution_index.json"
```

The script uploads a versioned registry artifact and a discoverable pointer to the configured clinical Meko datapack. It does not modify or publish the local index. The deployed app then reads the registry from Meko rather than depending on Streamlit's local filesystem. Keep the original index as a private backup; do not commit it.


## Demonstration

1. Patients: retrieve P010; inspect the potential medication-allergy conflict and supporting evidence.
2. Decision Evolution: start a new case, record V1, simulate an additional reported allergy and save V2. Medication review requires revalidation; lab dependencies remain unchanged.
3. Simulate missing HbA1c and save V3. Lab completeness requires revalidation, while medication inputs are unchanged. Try an administrative correction to show unrelated changes do not invalidate either tracked review.
4. Test sharing with the Clinical agent (limited summary after matching memory and artifact verification), then Billing (blocked). Reload the saved case after refresh and repeat clinical recall.
5. Privacy & Access: show application-level access separation and audit events. Analytics: explain first-run and cumulative results separately.

## Safety, privacy and deployment

- Fictional patient records only. Limited rules, no diagnosis or treatment authorization, no real-world clinical validation.
- An owner credential backs the application. Roles are enforced in the Python gateway, not independent agent credentials or visitor authentication. A public source repository does **not** imply a safe public live deployment.
- Keep the original local decision-case index, raw reports, audit logs and secrets private. The one-time migration stores the case-reference registry as a Meko artifact in the clinical datapack; the local index remains the recovery backup. A fresh host cannot reconstruct the original history from a patient ID alone.
- Do not expose this owner-backed, single-user prototype to anonymous internet users. Use local demonstration/recorded video or a controlled, authenticated deployment with persistent storage. Do not assume the UI navigation is security.
- Memory write acceptance is not proof of recall; a verified handoff is a separate check. Partial remote writes and concurrent edits are not production-hardened.

See [architecture and data flow](docs/ARCHITECTURE.md), [evaluation](docs/EVALUATION.md) and [demo script](docs/DEMO.md).
