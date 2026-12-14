# Evaluation and demonstration evidence

Historical development results reported from the original workspace:

| Report | Outcome |
|---|---|
| `evaluation_full_20261207_103209.json` | 30/100 first-run passes, search-based retrieval |
| `evaluation_full_20261210_142721.json` | 99/100 first-run passes, exact artifacts; 15.72 s mean completed workflow |
| `optimization_test_20261210_151442.json` | P052 individually passed all 19 checks; cumulative 100/100 |

The first-run improvement is 69 percentage points. Source-traceability criteria changed; the two measurements are not a controlled clinical accuracy or latency experiment. The original benchmark covers P002–P101 only; P001 is not registered. The raw reports are retained privately by the author; this document is a summary, not an independent audit or a reproduction of raw logs.

Offline tests: 12 artifact integration checks and 11 longitudinal checks used mock Meko responses. Live governance: 7/7; governed artifact: 6/6 verified retrievals and 4/4 forbidden requests blocked. These are application-level controls, not independent authentication.

Live P010 demonstration showed V1–V3 in the timeline, medication dependency changes on V2, lab dependency changes on V3, an accepted trace and one verified matching review in a limited clinical handoff. The billing handoff displayed access blocked with no review information shared. The saved case was recovered using the local reference index; preserving that index is essential. No claim of cross-machine index recovery or clinical safety is made.

Keep original reports unchanged. If publishing evidence later, redact credentials, workspace IDs, conversation IDs, raw memory and other private references; retain unredacted originals securely.
