# Architecture and access model

| Role | Authorized datapacks | Purpose |
|---|---|---|
| Clinical | Clinical | History and laboratory documentation |
| Pharmacy | Pharmacy | Medication and allergy information |
| Care plan | Clinical, pharmacy | Coordinated rule-based review and memory |
| Billing | Billing | Invoice, payment and insurance information |

`app.py` renders ten pages. `orchestrator.py` coordinates specialized agents under `agents/`. `security_gateway.py` governs role/tool/datapack access and logs authorization, denial and verification separately. `context_engine.py` selects explicit retrieval mode. `structured_context.py` resolves registry references and validates retrieved JSON. `meko_client.py` opens the MCP session. `memory_engine.py` handles verified historical decisions. `decision_evolution.py` and `decision_evolution_ui.py` implement separate P010 demonstration snapshots and reviews. `provision_artifacts.py` registers original synthetic records; `evaluate_system.py` measures 19 defined workflow checks.

```mermaid
flowchart TD
  A[Verified original clinical and pharmacy artifacts] --> B[Baseline synthetic snapshot V1]
  B --> C[Record simulated review]
  C --> D[Create next snapshot]
  D --> E[Compare declared decision dependencies]
  E --> F[Relevant change: revalidation required]
  E --> G[Unchanged dependencies: no new revalidation flag]
  F --> H[Simulated human review]
  G --> H
  H --> I[Store linked review and evidence in Meko]
  I --> J[Private local case index]
  I --> K[Matching memory and artifact verification]
  K --> L[Limited authorized clinical handoff]
  K --> M[Billing request blocked by gateway]
```

A changed content hash alone does not establish that a clinical decision is invalid. Dependency comparisons determine revalidation flags. Unchanged inputs do not mean clinical safety; earlier unresolved alerts are not automatically cleared. Stored historical snapshots are not real EHR changes. The local case index is a trusted pointer list, not a tamper-proof ledger. The current architecture is single-user and owner-backed; it requires further security engineering for public deployment.
