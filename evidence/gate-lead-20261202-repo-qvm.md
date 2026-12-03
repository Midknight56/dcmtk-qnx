| Test | Checks | Result | Number or last line | Time |
| --- | --- | --- | --- | --- |
| H1 | Host queue and scan station contracts | PASS | Outbox and scan station contracts passed | 0 s |
| T0 | Guest echo to host archive | PASS | Association accepted | 100 s |
| T1 | Original port build error retained | PASS | /home/qnx/build/dcmtk-qnx/foundation/_upstream/dcmtk/oficonv/libsrc/citrus_csmapper.c:66:3 | 0 s |
| T2 base | Base module suites | PASS | 275 of 275 passed | 211 s |
| T2 image | Image checks | PASS | 6 of 6 passed | 222 s |
| T2 network | Network module suites | PASS | 54 of 54 passed | 288 s |
| T3 | Cross and native test counts agree | PASS | 274 of 274 matched and passed on both builds | 502 s |
| T4 | Network exchanges and independent archive | PASS | 7 of 7 passed | 72 s |
| T5 | 1000 objects survive power and network cuts | PASS | T5 PASS: archive has 1000 unique ids, 1000 matching objects and 1002 requests | 405 s |
| T6 | Operator session from worklist to storage | PASS | 3 session checks and 4 tagger checks passed | 150 s |
| T7 | Build recipe works from clean checkout | PASS | 2 packages checked, order read, 4 echoes passed | 338 s |

Red: 0 of 11. Total time 2288 s.

Lane lead run, 2 Dec 2026: fresh clone with tools/qvm (sha256 equal to the source copy); scripts resolved qvm to the clone's tools/qvm. Empty DCMTK_GATE_WORK, guest prefix dcmtk-q11. No guest left up.
