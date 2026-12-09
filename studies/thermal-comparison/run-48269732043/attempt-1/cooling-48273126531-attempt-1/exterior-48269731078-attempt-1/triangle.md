# Triangle phase layout, coupled thermal field

Same cross-section dimensions, pitch, 20 kA, 50 Hz and surface-group heat transfer as the row study.
Only electromagnetic interaction between phases is modeled; outer thermal interaction is not.

| Case | Iterations | Loss W/m | Max conductor C | Max shell C | Max shell span K | Final residual K |
|---|---:|---:|---:|---:|---:|---:|
| circular-triangle-bonded | 6 | 2450.29 | 67.345811 | 37.508351 | 0.495262 | 0.0235686 |
| circular-triangle-isolated | 6 | 2501.07 | 68.901267 | 43.838423 | 9.229150 | 0.0232024 |
| four_angles-triangle-bonded | 6 | 2744.35 | 68.715591 | 40.289480 | 2.768843 | 0.0232342 |
| four_angles-triangle-isolated | 6 | 2794.6 | 70.990681 | 46.209511 | 10.985409 | 0.0228992 |

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732043/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:31Z.
