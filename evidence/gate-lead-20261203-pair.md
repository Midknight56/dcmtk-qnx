# Full gate run with the same run control, 3 December 2026

Fresh clone of commit 820f8d3, declared in that commit before it ran. Run from 12:48 PM to 2:37 PM with `TIMING_LOCK=/tmp/qnx-timing.lock DCMTK_GATE_WORK=<work> bash scripts/gate.sh`.
3 guests were active on the PC when it started. Row T8 waited for the shared timing lock and took it at 2:16 PM after a check found 3 or fewer active guests. A guest list read a moment later showed 4. The T8 table counts 4 to 5 active guests during the run, including the test's own guest.
Every time below was measured in the QEMU emulator on one x86_64 PC. The T8 time includes the wait for the lock.

| Test | Checks | Result | Number or last line | Time |
| --- | --- | --- | --- | --- |
| H1 | Host queue and scan station contracts | PASS | Outbox and scan station contracts passed | 0 s |
| T0 | Guest echo to host archive | PASS | Association accepted | 95 s |
| T1 | Original port build error retained | PASS | /home/qnx/build/dcmtk-qnx/foundation/_upstream/dcmtk/oficonv/libsrc/citrus_csmap | 0 s |
| T2 base | Base module suites | PASS | 275 of 275 passed | 218 s |
| T2 image | Image checks | PASS | 6 of 6 passed | 211 s |
| T2 network | Network module suites | PASS | 54 of 54 passed | 306 s |
| T3 | Cross and native test counts agree | PASS | 274 of 274 matched and passed on both builds | 352 s |
| T4 | Network exchanges and independent archive | PASS | 7 of 7 passed | 82 s |
| T5 | 1000 objects survive power and network cuts | PASS | PASS: 1000 of 1000 objects through /dev/dicom/outbox, 1000 distinct IDs, matchin | 630 s |
| T6 | Operator session from worklist to storage | PASS | 3 session checks and 4 tagger checks passed | 159 s |
| T7 | Build recipe works from clean checkout | PASS | 2 packages checked, order read, 4 echoes passed | 347 s |
| T8 | Capture keeps 100 frames a second while the outbox retries | PASS | PASS: at least 90 % of capture deadlines met in each phase. The archive stored 2 | 3935 s |
| T9 | Stations get archive results as pulses, no polling | PASS | PASS 20 images, 20 first outcomes, 5 retry outcomes, 0 status polls | 99 s |
| T10 | Outbox starts at boot as qnxuser and refuses other users | PASS | PASS user1 was refused with EACCES | 115 s |

Red: 0 of 14. Total time 6549 s.

## T8 capture deadlines

    Measured in the QEMU emulator on an x86_64 PC.
    A frame copy that ends more than one 10 ms period after its tick misses the deadline.
    Pass rule: at least 90 % on time in the Retry and Drain phases.
    | Phase | Frames | Deadlines met | Missed | On time | Active guests |
    | --- | ---: | ---: | ---: | ---: | ---: |
    | Retry | 30000 | 29985 | 15 | 100.0 % | 4 to 5 |
    | Retry with load, priority 20 | 15000 | 14986 | 14 | 99.9 % | 4 to 5 |
    | Retry with load, priority 8 | 15000 | 9000 | 6000 | 60.0 % | 4 to 5 |
    | Drain | 30000 | 30000 | 0 | 100.0 % | 4 |
    Same run, same guest, same two load threads at priority 11: priority 20 met 14986 of 15000 (99.9 %), priority 8 met 9000 of 15000 (60.0 %). Measured, not part of the pass rule.
    PASS: at least 90 % of capture deadlines met in each phase. The archive stored 200 instances.
    Guest stopped.

The earlier control at priority 8 ran in another run with 5 to 11 guests active: [tests-capture-before.txt](tests-capture-before.txt). It is kept as history.
