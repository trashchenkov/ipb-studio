# Metallic return path pilot

100 m, 20 kA RMS, 50 Hz; explicit Cu round conductor at (0,-2200) mm, radius 25 mm, 75 C.
Agrawal §31.2.2 and §31.3 describe single-point grounding and a separate ground bus.
This is a hypothetical metallic return path, not a station grounding grid or an earth-fault calculation.

| Case | Return current A RMS | Max shell current kA | Bmax 3 m uT | Return loss W/m | End links kW | Field error / peak % |
|---|---:|---:|---:|---:|---:|---:|
| one_point | 1.94896e-06 | 21.8994 | 78.1226 | 0.00378721 | 382.081 | 2.45941e-05 |
| two_point_ideal | 3.77516 | 20.226 | 26.802 | 0.0003889 | 0 | 6.28501e-05 |
| two_point_equal | 4.48674 | 20.2564 | 30.7689 | 0.000544853 | 24.0496 | 5.47557e-05 |
| two_point_defect | 224.896 | 21.8391 | 72.0027 | 0.798412 | 381.169 | 2.4369e-05 |
| two_point_resistive | 223.67 | 21.8422 | 71.9157 | 0.789765 | 381.099 | 2.86945e-05 |

Ideal shared four-conductor reference current error: 2.56414e-06%.
Floating shells with open return reference current error: 1.79186e-06%.
No ground potential rise, touch/step voltage, ground fault, soil current, or thermal qualification is predicted.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/47341099866/attempts/1, commit e7a9c803af8c0a93e25c9a93cc239ef492527205.
Source run created at: 2026-12-04T13:10:05Z.
