# Full gate run, 3 December 2026

Fresh clone of commit d9669a7, run from 9:59 AM to 10:52 AM with `DCMTK_GATE_WORK=<work> GUEST_LIMIT=4 GUEST_PREFIX=dcmtk-gate bash scripts/gate.sh`.
3 guests were active on the PC when it started. Every time below was measured in the QEMU emulator on one x86_64 PC.


| Test | Checks | Result | Number or last line | Time |
| --- | --- | --- | --- | --- |
| H1 | Host queue and scan station contracts | PASS | Outbox and scan station contracts passed | 0 s |
| T0 | Guest echo to host archive | PASS | Association accepted | 88 s |
| T1 | Original port build error retained | PASS | /home/qnx/build/dcmtk-qnx/foundation/_upstream/dcmtk/oficonv/libsrc/citrus_csmap | 0 s |
| T2 base | Base module suites | PASS | 275 of 275 passed | 194 s |
| T2 image | Image checks | PASS | 6 of 6 passed | 192 s |
| T2 network | Network module suites | PASS | 54 of 54 passed | 284 s |
| T3 | Cross and native test counts agree | PASS | 274 of 274 matched and passed on both builds | 319 s |
| T4 | Network exchanges and independent archive | PASS | 7 of 7 passed | 75 s |
| T5 | 1000 objects survive power and network cuts | PASS | PASS: 1000 of 1000 objects through /dev/dicom/outbox, 1000 distinct IDs, matchin | 560 s |
| T6 | Operator session from worklist to storage | PASS | 3 session checks and 4 tagger checks passed | 159 s |
| T7 | Build recipe works from clean checkout | PASS | 2 packages checked, order read, 4 echoes passed | 449 s |
| T8 | Capture keeps 100 frames a second while the outbox retries | PASS | PASS: at least 90 % of capture deadlines met in each phase, against 59.7 % in th | 698 s |
| T9 | Stations get archive results as pulses, no polling | PASS | PASS 20 images, 20 first outcomes, 5 retry outcomes, 0 status polls | 85 s |
| T10 | Outbox starts at boot as qnxuser and refuses other users | PASS | PASS user1 was refused with EACCES | 99 s |

Red: 0 of 14. Total time 3202 s.

## T2 module counts
| Module | Passed | Run | Result | Source |
| --- | --- | --- | --- | --- |
| ofstd | 79 | 79 | PASS | upstream |
| oficonv | 57 | 57 | PASS | upstream |
| dcmdata | 139 | 139 | PASS | upstream |
| dcmimgle | 1 | 1 | PASS | our checks |
| dcmimage | 1 | 1 | PASS | our checks |
| dcmjpeg | 2 | 2 | PASS | our checks |
| dcmjpls | 2 | 2 | PASS | our checks |
| dcmnet | 42 | 42 | PASS | upstream |
| dcmtls | 2 | 2 | PASS | upstream |
| dcmqrdb | 7 | 7 | PASS | upstream |
| dcmwlm | 3 | 3 | PASS | upstream |

T2 detail: [gate-t2-wuQsEuul.md](gate-t2-wuQsEuul.md)

## T8 capture detail

Full output: [history/tests-capture-d9669a7.txt](history/tests-capture-d9669a7.txt)

QNX_HOST=/home/qnx/qnx800/host/linux/x86_64
QNX_TARGET=/home/qnx/qnx800/target/qnx
MAKEFLAGS=-I/home/qnx/qnx800/target/qnx/usr/include
Measured in the QEMU emulator on an x86_64 PC.
A frame copy that ends more than one 10 ms period after its tick misses the deadline.
Pass rule: at least 90 % on time in each phase. Saved control at priority 8: 35806 of 60000 on time.
| Phase | Frames | Deadlines met | Missed | On time | Active guests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retry | 30000 | 29981 | 19 | 99.9 % | 1 to 2 |
| Drain | 30000 | 30000 | 0 | 100.0 % | 1 |
PASS: at least 90 % of capture deadlines met in each phase, against 59.7 % in the control. The archive stored 200 instances.
Guest stopped.
