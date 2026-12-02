# First checks, entry 11 (DCMTK for QNX)

Detail for each check is in `evidence/first-checks/`.

| Check | Result | Proof | What it changes |
| --- | --- | --- | --- |
| C1 native build of ofstd and dcmdata on the guest | PASS | `first-checks/11-C1-C5.md`: test exit 1 before, exit 0 after; DCMTK 3.7.1 commit 108acdae | The configure answers are saved in `first-checks/11-tryrun-native.txt` for the cross build (C2). |
| C2 cross build with qcc | PASS | `first-checks/11-C2.md`: before "strlcpy and strlcat undeclared", exit 1; after ofstd, oficonv, dcmdata built, exit 0; dictionary test on the guest 1 succeeded, 0 failed | Cross build is a working way, not only native. Full guest suites: ofstd 77 of 78 (ofstd_ftoa, large numbers), dcmdata 138 of 139 (dcmdata_condition_FD). Both failures go to 11-A (it owns those modules and T2). |
| C3 echoscu on the guest to storescp on the host | PASS | `first-checks/11-C3-C4.md`: "Association Accepted", "Received Echo Response (Success)"; before: "0006:0213 Data dictionary missing" | The guest needs the DCMTK data dictionary in place; the port installs it. |
| C4 independent archive accepts one object | PASS | Orthanc on the host listed one instance, PatientName TEST^PHANTOM (made up data) | Orthanc is the independent archive for the gate. |
| C5 time of a full native build (4 GB, 8 CPUs) | PARTIAL | Configure 264.4 s. Build stopped at 150.2 s, 8 of 115 targets, exit 2: three network functions did not link, because `-lsocket` was missing. | Plan fallback applied: the gate builds only the modules the product needs; the full build is a separate run. The `-lsocket` link goes in the port. The full time is measured again after that fix. |
