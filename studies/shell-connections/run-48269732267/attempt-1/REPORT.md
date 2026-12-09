# Finite end resistance of IPB shells

Four-angle row geometry, 20 kA RMS balanced ABC, 50 Hz, uniform section length 100 m.
Equal total branch resistance per shell; half at each end, common floating nodes, no ground return.
These are synthetic resistance settings, not contact measurements. All finite cases are direct FEMM re-solves.

| R per shell mOhm | Max shell current kA RMS | Shell loss W/m | End loss kW | Bmax 3 m uT | Bmax 5 m uT | Loop residual % |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 20.2269 | 1443.73 | 0 | 26.5106 | 7.22227 | 7.06429e-06 |
| 1 | 20.8748 | 1413.91 | 1073.48 | 237.337 | 72.061 | 7.59259e-06 |
| 10 | 9.53026 | 1695.16 | 1832.75 | 1048 | 319.797 | 5.1895e-06 |
| 100 | 1.05371 | 1878.87 | 244.929 | 1167.97 | 361.895 | 3.02979e-06 |
| 1000 | 0.105111 | 1886.8 | 24.7001 | 1166.07 | 362.182 | 4.91803e-06 |

Independent ideal bonded solution: Bmax 3m = 26.5106 uT.
Independent isolated solution: Bmax 3m = 1165.66 uT.
R=0: relative shell-current error = 5.4397e-06%, external field error / max = 0.000268466%, total loss error = 3.11006e-06%.
The longitudinal impedance is per metre, not an arbitrary series resistance of the 2D section.
Current and voltage balance, passivity, reciprocity and real power balance checked. No local end fields, grounding or intermediate bonds are modeled.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732267/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:32Z.
