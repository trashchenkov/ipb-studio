# Steady fixed-loss thermal field — mesh study

Metal 2→1 mm; interior air 35→17.5 mm, same outer field boundary. Temperature differences are numerical sensitivity, not physical accuracy.

| Case | Max conductor °C | Max shell °C | Max local conductor span K | Max local shell span K |
|---|---:|---:|---:|---:|
| circular-bonded-h2 | 61.291913 | 39.617265 | 0.293221 | 0.820134 |
| circular-bonded-h1 | 61.294836 | 39.614595 | 0.291832 | 0.819496 |
| four_angles-bonded-h2 | 64.134721 | 42.639175 | 1.552529 | 3.591056 |
| four_angles-bonded-h1 | 64.101966 | 42.619428 | 1.545415 | 3.581595 |
| four_angles-isolated-h2 | 73.793226 | 64.150566 | 5.070488 | 24.463151 |

| Shape | Max mean temperature change K | Max peak temperature change K | Max local-span change K |
|---|---:|---:|---:|
| circular | 0.00422269 | 0.00453693 | 0.00299234 |
| four_angles | 0.0247655 | 0.0327548 | 0.0139885 |

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48146505832/attempts/1, commit 1145566cc374ef8b457f552bff4f604d2b9da99f.
Source run created at: 2026-12-08T19:49:02Z.
