# Intermediate shell bonds with a continuous metallic return

100 m, 20 kA RMS, explicit copper return from study 47341099866. All four schemes use two uniform sections.
Open return attachment is an exact constraint. The same return conductor remains in the FEMM geometry.

| Case | IG section 1 A | IG section 2 A | Bmax 3m section 1 uT | Bmax 3m section 2 uT | Intermediate G link A | All links kW | Max field error / peak % |
|---|---:|---:|---:|---:|---:|---:|---:|
| ends_only | 203.601 | 203.601 | 117.621 | 34.9377 | 1.25889e-05 | 317.269 | 8.03019e-05 |
| all_stations | 402.531 | 4.90434 | 111.996 | 31.4544 | 398.634 | 316.175 | 5.35689e-05 |
| one_attachment | 1.54733e-06 | 1.35593e-06 | 123.445 | 31.5284 | 2.16709e-06 | 318.364 | 5.46263e-05 |
| off_center | 172.998 | 9.90011 | 163.507 | 29.5397 | 175.749 | 95.1103 | 5.81255e-05 |

Eight direct FEMM section calculations and global projected KVL, open-link continuity, KCL and power closure verified.
No conductive soil, station grid, ground fault, end-field or contact temperature is simulated.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/47344041985/attempts/1, commit d0eb48c17d568ee77de276882e38421a1d1e86b6.
Source run created at: 2026-12-04T13:28:02Z.
