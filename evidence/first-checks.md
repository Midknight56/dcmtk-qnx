# First checks, entry 11 (DCMTK for QNX)

Detail for each check is in `evidence/first-checks/`.

| Check | Result | Proof | What it changes |
| --- | --- | --- | --- |
| C1 native build of ofstd and dcmdata on the guest | PASS | `first-checks/11-C1-C5.md`: test exit 1 before, exit 0 after; DCMTK 3.7.1 commit 108acdae | The configure answers are saved in `first-checks/11-tryrun-native.txt` for the cross build (C2). |
| C2 cross build with qcc | running (l5-sol-b) | | |
| C3 echoscu on the guest to storescp on the host | running (l5-sol-e) | | |
| C4 independent archive accepts one object | running (l5-sol-e) | | |
| C5 time of a full native build (4 GB, 8 CPUs) | PARTIAL | Configure 264.4 s. Build stopped at 150.2 s, 8 of 115 targets, exit 2: three network functions did not link, because `-lsocket` was missing. | Plan fallback applied: the gate builds only the modules the product needs; the full build is a separate run. The `-lsocket` link goes in the port. The full time is measured again after that fix. |
