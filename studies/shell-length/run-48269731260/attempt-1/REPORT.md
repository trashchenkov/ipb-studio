# Physical length and end resistance of a uniform IPB section

Scientific reference model: verified FEMM run 47163476667. RMS complex field and voltage response extracted from three basis solutions of https://github.com/trashchenkov/ipb-studio/actions/runs/47163476667/attempts/1.
The length L enters only the longitudinal circuit equations and total loss integration. FEMM remains a 1 m deep 2D section.
The 8 m case is a mathematical sensitivity check, not a validated short physical duct; finite-length end effects are excluded.

| L m | R mOhm | Max shell current kA | Bmax at 3 m uT | End loss kW | Total loss kW | Field error / peak % | Section loss error % |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 | 1 | 7.91613 | 1089.85 | 128.082 | 155.782 | 5.09251e-06 | 3.02851e-05 |
| 8 | 10 | 0.842708 | 1167.82 | 15.7112 | 44.5127 | 3.54115e-06 | 4.09047e-06 |
| 50 | 1 | 19.9836 | 439.88 | 873.644 | 1029.88 | 1.93555e-05 | 2.93521e-05 |
| 50 | 10 | 5.1631 | 1140.3 | 559.534 | 736.115 | 4.26053e-06 | 1.99222e-05 |
| 300 | 1 | 20.6473 | 94.1357 | 1177.22 | 2122.58 | 8.8423e-05 | 5.16803e-06 |
| 300 | 10 | 17.8261 | 649.551 | 6456.92 | 7405.25 | 1.19932e-05 | 3.94291e-05 |

All 72 probe magnitudes and total section Joule loss are checked against each direct FEMM solution, not interpolated from magnitudes.
The real power of main and shell terminals equals distributed Joule loss; the end resistance loss is accounted separately.
The existing uncertainty due to finite boundary and air mesh remains. Contact resistances and lengths are synthetic. No thermal steady state is implied.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269731260/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:31Z.
