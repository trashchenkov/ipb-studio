# Unequal end-link resistance study

100 m, four-angle conductors, 20 kA RMS, 50 Hz. Six individual resistances in microohms (ABC start, ABC end).
EPRI 1015057 (2007), section 11.4.2 and Table 11-1 motivate the microohm scale; 200 microohms is a ground-connection maintenance guideline, NOT an end-link criterion.
All settings are hypothetical. Local temperatures cannot be inferred from these losses without a thermal model.

| Case | Max shell current kA | Bmax at 3 m uT | End losses kW | Max single-link loss kW | Total loss kW | Field error / peak % |
|---|---:|---:|---:|---:|---:|---:|
| equal10 | 20.2575 | 30.4412 | 24.0494 | 4.10367 | 340.068 | 0.000252535 |
| b_start50 | 20.3403 | 31.4626 | 40.0427 | 20.018 | 355.998 | 0.000261138 |
| b_start100 | 20.4421 | 33.1693 | 59.9415 | 39.9366 | 375.813 | 0.000263762 |
| b_start200 | 20.6396 | 37.0958 | 99.3587 | 79.4009 | 415.045 | 0.000260355 |
| b_start1000 | 21.8995 | 76.8072 | 382.079 | 362.804 | 695.605 | 0.000143986 |
| b_end200 | 20.6396 | 37.0958 | 99.3587 | 79.4009 | 415.045 | 0.000260355 |
| a_start200 | 20.4222 | 55.0307 | 98.2265 | 77.8421 | 415.713 | 0.00015257 |
| c_start200 | 20.2101 | 55.3766 | 101.318 | 81.6894 | 415.712 | 0.00010143 |

Independent direct FEMM solutions verify 72 field probes, total distributed loss, loop voltage and power closure.
B-start200 versus B-end200: currents, fields and total losses agree; the local link losses exchange ends.
No ground return, longitudinal variation, 3D end fields, thermal qualification or manufacturer limit is claimed.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/47335831401/attempts/1, commit b3cb8dcb067456d78a258acb81c56c385558fd8e.
Source run created at: 2026-12-04T12:36:38Z.
