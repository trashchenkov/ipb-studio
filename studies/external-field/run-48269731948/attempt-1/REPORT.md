# IPB: sensitivity of the external magnetic field

24 nominal FEMM solves; four-angle conductor; 20 kA RMS, 50 Hz, fixed 105/95 C.
Exterior air and boundary changed separately; final state also refines metal.
B is RMS vector magnitude, sampled directly on 24 angles per ring at 3/4/5 m.
Interior air mesh remains fixed; the numerical mesh can change outside the targeted region.

| Layout | Shells | State | Metal mm | Exterior air mm | Radius m | Elements | Total loss W/m | Bmax 3m mT | Bmax 4m mT | Bmax 5m mT |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| row | bonded | base | 2 | 250 | 12.0 | 297883 | 3160.7111 | 0.0265106 | 0.0114494 | 0.0072223 |
| row | bonded | air125 | 2 | 125 | 12.0 | 343715 | 3160.7063 | 0.0259084 | 0.0113627 | 0.0072221 |
| row | bonded | air62 | 2 | 62.5 | 12.0 | 529725 | 3160.7087 | 0.0258590 | 0.0113746 | 0.0072053 |
| row | bonded | radius18 | 2 | 62.5 | 18.0 | 842007 | 3160.6797 | 0.0250894 | 0.0107677 | 0.0065747 |
| row | bonded | radius24 | 2 | 62.5 | 24.0 | 1284275 | 3160.6193 | 0.0247451 | 0.0105693 | 0.0063661 |
| row | bonded | metal1 | 1 | 62.5 | 24.0 | 1770571 | 3159.3473 | 0.0247815 | 0.0105365 | 0.0063589 |
| row | isolated | base | 2 | 250 | 12.0 | 297883 | 3606.6145 | 1.1656598 | 0.5787793 | 0.3624081 |
| row | isolated | air125 | 2 | 125 | 12.0 | 343715 | 3611.3746 | 1.1610662 | 0.5765648 | 0.3633903 |
| row | isolated | air62 | 2 | 62.5 | 12.0 | 529725 | 3613.8250 | 1.1622620 | 0.5776615 | 0.3628588 |
| row | isolated | radius18 | 2 | 62.5 | 18.0 | 842007 | 3641.2977 | 1.1246536 | 0.5466300 | 0.3319385 |
| row | isolated | radius24 | 2 | 62.5 | 24.0 | 1284275 | 3650.5959 | 1.1074605 | 0.5358652 | 0.3223753 |
| row | isolated | metal1 | 1 | 62.5 | 24.0 | 1770571 | 3648.4387 | 1.1047268 | 0.5340580 | 0.3217268 |
| triangle | bonded | base | 2 | 250 | 12.0 | 295221 | 3160.8340 | 0.0172420 | 0.0090663 | 0.0058185 |
| triangle | bonded | air125 | 2 | 125 | 12.0 | 341166 | 3160.8292 | 0.0168793 | 0.0090369 | 0.0057747 |
| triangle | bonded | air62 | 2 | 62.5 | 12.0 | 527407 | 3160.8305 | 0.0168743 | 0.0090382 | 0.0057673 |
| triangle | bonded | radius18 | 2 | 62.5 | 18.0 | 844263 | 3160.7803 | 0.0165543 | 0.0087285 | 0.0054909 |
| triangle | bonded | radius24 | 2 | 62.5 | 24.0 | 1282805 | 3160.7749 | 0.0164184 | 0.0086541 | 0.0054130 |
| triangle | bonded | metal1 | 1 | 62.5 | 24.0 | 1770180 | 3159.3513 | 0.0164282 | 0.0086521 | 0.0054033 |
| triangle | isolated | base | 2 | 250 | 12.0 | 295221 | 3201.4919 | 0.4383058 | 0.2387368 | 0.1530323 |
| triangle | isolated | air125 | 2 | 125 | 12.0 | 341166 | 3205.4515 | 0.4333365 | 0.2379118 | 0.1523601 |
| triangle | isolated | air62 | 2 | 62.5 | 12.0 | 527407 | 3207.1408 | 0.4324133 | 0.2378314 | 0.1522236 |
| triangle | isolated | radius18 | 2 | 62.5 | 18.0 | 844263 | 3216.4609 | 0.4241306 | 0.2296861 | 0.1453038 |
| triangle | isolated | radius24 | 2 | 62.5 | 24.0 | 1282805 | 3219.7590 | 0.4258840 | 0.2273342 | 0.1431493 |
| triangle | isolated | metal1 | 1 | 62.5 | 24.0 | 1770180 | 3217.6498 | 0.4246810 | 0.2277232 | 0.1431027 |

Reused and revalidated cases: 0 of 24.

## Controlled changes

Changes are old minus new, normalized by the new state. Field delta is worst point difference divided by the new global peak.
PASS is a diagnostic for integrated region losses and external sample magnitudes only.

| Layout | Shells | Change | Total loss delta % | Worst region loss delta % | Field delta / peak % | Absolute max field delta uT | Screen |
|---|---|---|---:|---:|---:|---:|---|
| row | bonded | external air 250 -> 125 mm | 0.000154345 | 0.00361335 | 4.21658 | 1.09245 | REVIEW |
| row | bonded | external air 125 -> 62.5 mm | -7.778e-05 | 0.00421869 | 1.22202 | 0.316002 | REVIEW |
| row | bonded | boundary 12 -> 18 m | 0.000918208 | 0.0116293 | 3.88351 | 0.974348 | REVIEW |
| row | bonded | boundary 18 -> 24 m | 0.00191034 | 0.0107415 | 1.49026 | 0.368766 | REVIEW |
| row | bonded | metal 2 -> 1 mm | 0.0402626 | 0.0646819 | 0.656645 | 0.162727 | PASS |
| row | isolated | external air 250 -> 125 mm | -0.131809 | 0.308765 | 1.10477 | 12.8271 | REVIEW |
| row | isolated | external air 125 -> 62.5 mm | -0.0678076 | 0.187681 | 1.19537 | 13.8933 | REVIEW |
| row | isolated | boundary 12 -> 18 m | -0.754477 | 1.53504 | 3.66478 | 41.2161 | REVIEW |
| row | isolated | boundary 18 -> 24 m | -0.254701 | 0.521478 | 1.55248 | 17.1931 | REVIEW |
| row | isolated | metal 2 -> 1 mm | 0.0591258 | 0.0669704 | 0.354616 | 3.91754 | PASS |
| triangle | bonded | external air 250 -> 125 mm | 0.000153583 | 0.000756439 | 2.22534 | 0.375622 | REVIEW |
| triangle | bonded | external air 125 -> 62.5 mm | -4.10145e-05 | 0.000861454 | 1.08035 | 0.182301 | REVIEW |
| triangle | bonded | boundary 12 -> 18 m | 0.00158548 | 0.00297479 | 2.70237 | 0.447358 | REVIEW |
| triangle | bonded | boundary 18 -> 24 m | 0.000172878 | 0.000401536 | 1.41666 | 0.232593 | REVIEW |
| triangle | bonded | metal 2 -> 1 mm | 0.0450601 | 0.0824263 | 0.665849 | 0.109387 | PASS |
| triangle | isolated | external air 250 -> 125 mm | -0.123528 | 0.277444 | 2.27511 | 9.85888 | REVIEW |
| triangle | isolated | external air 125 -> 62.5 mm | -0.052673 | 0.118565 | 1.29561 | 5.60237 | REVIEW |
| triangle | isolated | boundary 12 -> 18 m | -0.289763 | 0.654217 | 2.57484 | 10.9207 | REVIEW |
| triangle | isolated | boundary 18 -> 24 m | -0.102433 | 0.225651 | 1.31622 | 5.60556 | REVIEW |
| triangle | isolated | metal 2 -> 1 mm | 0.0655532 | 0.0843923 | 0.610431 | 2.59238 | PASS |

A passing increment does not guarantee an asymptotic limit. Assess the air, boundary and final metal increments independently.
The circular conductor has not been repeated in this sensitivity study. No local force density, temperature field or industrial validation is claimed.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269731948/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:31Z.
