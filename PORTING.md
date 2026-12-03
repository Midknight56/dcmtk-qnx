# Porting DCMTK to QNX 8.0

The port uses DCMTK 3.7.1. The [fetch record](evidence/fetch.txt) identifies the source revision.

## Optional signal restart flag

The package build reported `error: 'SA_RESTART' was not declared in this scope; did you mean 'ERESTART'?` in `storescp.cc:1041`. This is in [line 1668 of the package build log](evidence/logs/t7-fork-before.txt#L1668). In the QNX 8.0 kit, `signal.h:163` leaves the flag commented out. QNX 8.0 documents `SA_NOCLDSTOP` among its [signal handler flags](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/s/sigaction_struct.html).

The [signal flag patch](patches/dcmnet-guard-sa-restart.patch) keeps `SA_NOCLDSTOP` and adds `SA_RESTART` only when the header defines it. The [package test](build-files/ports/dcmtk/test-t7.sh) sends three echo requests to `storescp --fork`. It checks for an echo response and a child process exit before the next request. The [package test log](evidence/logs/t7-fork-after.txt#L5261) ends the three requests with `T7: fork echo 3 succeeded and child 1134622 exited`. The patch and test are on `piece/recipe`.

## Host identifier

The [first guest check](evidence/first-checks/11-C2.md#guest-tests) records that `qnxqemu` was missing from `/etc/hosts`. The focused `dcmdata_generateUniqueIdentifier` run reported `Test exit: 124` in [line 3 of its log](evidence/logs/before-dcmdata-uid-regression.txt#L3). The [Arm configuration log](evidence/tests-t3-aarch64-build.txt#L167) records `Looking for gethostid - not found`. QNX 8.0 documents [how its network stack uses the hosts file](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/migrate_app.html).

The [identifier patch](patches/dcmdata-sequence-and-uid.patch) uses `getifaddrs` to find the first nonempty local link address outside the loopback interface. It uses a checksum of that address as the host part of the identifier. This avoids a name lookup. The [focused identifier result](evidence/tests-t2-base.txt#L13) reports `1 succeeded, 0 failed`.

## Sequence test memory

The [first guest run](evidence/first-checks/11-C2.md#guest-tests) printed `Running test 'dcmdata_sequenceInsert'...` followed by `Remote test exit: 139`. The test placed 99,999 pointers on the stack. The pointer array alone exceeds the [QNX 8.0 default main thread stack of 512 KB](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/process_stack.html) on x86_64.

The [sequence patch](patches/dcmdata-sequence-and-uid.patch) moves the pointer array into an `OFVector` on the heap. The [focused sequence result](evidence/tests-t2-base.txt#L4) reports `1 succeeded, 0 failed`.

## Decimal conversion

The [first guest check](evidence/first-checks/11-C2.md#guest-tests) records the large number mismatch in `ofstd_ftoa` and `FAILED test 'dcmdata_condition_FD'`. [Line 10 of the ofstd log](evidence/logs/before-ofstd-regression.txt#L10) shows `(inf) should equal (1.79769e+308)`. QNX 8.0 [supports C++17 with libc++](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/c_apps.html).

The [decimal patch](patches/ofstd-decimal-conversion.patch) reads into a wider number before rounding to `double`. It accepts values that round to the largest finite magnitude and rejects true overflow. It uses C++17 `std::to_chars` for fixed decimal output. The same patch adds checks for equality, overflow, exact digits and padding. The [focused number results](evidence/tests-t2-base.txt#L1) report `1 succeeded, 0 failed` for each of the formatting, parsing and DICOM number comparison checks.

## QNX declarations

The [first cross build](evidence/first-checks/11-C2.md#first-build) reported `error: '::strlcpy' has not been declared; did you mean 'strncpy'?` and the same kind of error for `strlcat`. The [foundation build log](evidence/cross-before.txt#L7) also records an undeclared `PTHREAD_RWLOCK_INITIALIZER`. QNX 8.0 documents that [feature settings control which declarations are visible](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/devel_ConformingToStandards.html).

The [compiler settings](cmake/qnx.toolchain.cmake) define `_QNX_SOURCE` for C and C++. The [rebuild log](evidence/cross-after.txt#L3) records `Built target echoscu`. The [C2 result](evidence/first-checks/11-C2.md#final-build) records `PASS: ofstd, oficonv and dcmdata built. ofstd_tests is ready.`

## Socket library

The [full build check](evidence/first-checks/11-C1-C5.md#c5) records `undefined reference to getnameinfo`, `undefined reference to getaddrinfo` and `undefined reference to freeaddrinfo`. The same record locates all three functions in `libsocket.so.4`. QNX 8.0 describes [how to link the socket library](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/devel_LINKINGYOUR.html).

The [compiler settings](cmake/qnx.toolchain.cmake) add `-lsocket` to both C and C++ links. The [toolchain test](cmake/tests/toolchain/CMakeLists.txt) checks both languages. [C2](evidence/first-checks/11-C2.md#final-build) records `Linking CXX executable bin/ofstd_tests` and `Probe exit: 0`.

## Cross build probe answers

The [native configuration record](evidence/first-checks/11-tryrun-native.txt) shows one configure time run of `config/tests/iconv.cc` and `RUN_RESULT:INTERNAL=0`. The [C2 setup](evidence/first-checks/11-C2.md#commands) disables these runs during the cross build. QNX 8.0 describes [building on the host and running on the target](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/devel_SELFORCROSS.html).

The [answer file](cmake/qnx-tryrun-answers.cmake) sets `DCMTK_NO_TRY_RUN`. For x86_64 it records the measured values `TRUE` and `AbortTranscodingOnIllegalSequence` for the iconv flags probe. It leaves the Arm flags and the default encoding answer unset. The [build script](scripts/build-cross.sh) selects the bundled `oficonv` by default. [T3](evidence/tests-t3.txt#L7) reports `PASS: T3 native and cross suite results match.` The [Arm log](evidence/tests-t3-aarch64-build.txt#L970) records the build of the three test programs.

## TLS test log level

The two encrypted connection tests set their logger to debug and sent it to [standard error](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/s/stderr.html). The [baseline log](evidence/logs/dcmtls-baseline-direct.txt#L2) contains `DEBUG: Configured a total of 1 presentation contexts for SCU` at the default log level. This setting came from DCMTK test code.

The [log level patch](patches/dcmtls-respect-test-log-level.patch) removes the forced debug setting so the tests use the runner's chosen level. The [T2 network result](evidence/tests-t2-network.txt#L5) records 2 of 2 `dcmtls` cases passed. The [focused log](evidence/logs/dcmtls-debug-verified.txt#L164) shows debug lines when requested and records `1 succeeded, 0 failed`.

## Guest data files

The [first echo](evidence/first-checks/11-C3-C4.md#c3-guest-echo) reported `E: Echo Failed: 0006:0213 Data dictionary missing`. The [character conversion check](evidence/first-checks/11-C2.md#guest-tests) records 71 passes and 7 failures when only the test program was copied. Six cases needed the conversion data folders.

The [T3 test setup](cmake/test-cross.sh) gives DCMTK those paths as [environment variables](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/g/getenv.html). It sets `DCMDICTPATH` for the dictionaries and `DCMICONVPATH` for the folder containing `esdb` and `csmapper`. With the files on the guest, [C3](evidence/first-checks/11-C3-C4.md#c3-guest-echo) reports `Received Echo Response (Success)` and [C2](evidence/first-checks/11-C2.md#guest-tests) records that all six character conversion cases passed.

## Completion pulses to the station

A station first learned the result of a send by reading the status file again and again. The outbox now tells it. The station registers a pulse [a short message that never blocks the sender] with `MsgRegisterEvent` on its open device handle. The daemon calls `MsgDeliverEvent` after it saves each outcome, and the station waits in `MsgReceivePulse`. The [device protocol](product/outbox/resmgr/PROTOCOL.md#receive-completion-events) gives the steps. The [event test](evidence/tests-events.txt) records 20 images, 20 first outcomes, 5 retry outcomes and 0 status polls, and an early exit that released its registration.

## Start at boot as a normal user

The outbox starts from the image startup hook through [outbox-start.sh](product/outbox/boot/outbox-start.sh). It registers `/dev/dicom/outbox` as root, then switches to `qnxuser` and drops process abilities with `procmgr_ability` before it reads any queued image. The [boot notes](product/outbox/boot/README.md) give the install steps. The [boot test](evidence/tests-boot.txt) records the daemon running as `qnxuser`, one image sent after boot, and `user1` refused with `EACCES`.

## Capture deadlines while the outbox retries

The [capture loop](product/outbox/tests/capture/capture_loop.c) copies a 1 MiB frame every 10 ms. A timer pulse wakes it at priority 20 under `SCHED_FIFO`. The outbox sender runs below it. The test reads the sender priority with `SchedGet` and stops if the order is wrong. A control run puts the capture at priority 8 under two load threads at priority 11. The guest shares the PC's cores with other emulated guests, so a host pause shows as a late frame whatever the priority.

The pass rule comes from the control. The [control results](evidence/tests-capture-before.txt) show 35806 of 60000 frames on time at priority 8, which is 59.7 %. The gate at 820f8d3 also ran the control in the same run, with the same guest and load: priority 20 met 14986 of 15000 and priority 8 met 9000 of 15000 ([capture test](evidence/tests-capture.txt)). At priority 20, each phase must have at least 90 % of frames on time, 30 points above the control. This rule was written and committed on 3 December 2026 before the run that it judges. The 90 % line comes from the control margin and was set after the earlier 99.24 % reading below. The [capture results](evidence/tests-capture.txt) give the counts and the number of active guests.

An earlier rule asked for 99 %. We added that line at 2:16 AM on 3 December 2026, after a run had read 99.24 % (59543 of 60000). A pass line chosen after seeing the number does not test anything, so we replaced it with the rule above. The [earlier run](evidence/history/tests-capture-20261203-0216-99-line.txt) is kept as it was.

## Test results

These are the T2 counts from the guest. The four image modules in DCMTK 3.7.1 have no upstream test source files. Their `tests` folders hold 0 source files. The [image results](evidence/tests-t2-image.txt) record dimensions and pixel differences for our checks.

| Module | Upstream tests run on QNX | Passed | Evidence |
| --- | ---: | ---: | --- |
| ofstd | 79 | 79 | [Base tests](evidence/tests-t2-base.txt#L22) |
| oficonv | 57 | 57 | [Base tests](evidence/tests-t2-base.txt#L19) |
| dcmdata | 139 | 139 | [Base tests](evidence/tests-t2-base.txt#L16) |
| dcmnet | 42 | 42 | [Network tests](evidence/tests-t2-network.txt#L4) |
| dcmtls | 2 | 2 | [Network tests](evidence/tests-t2-network.txt#L5) |
| dcmqrdb | 7 | 7 | [Network tests](evidence/tests-t2-network.txt#L6) |
| dcmwlm | 3 | 3 | [Network tests](evidence/tests-t2-network.txt#L7) |
| dcmimgle | 0 | 1 of 1 | [our checks](evidence/tests-t2-image.txt) |
| dcmimage | 0 | 1 of 1 | [our checks](evidence/tests-t2-image.txt) |
| dcmjpeg | 0 | 2 of 2 | [our checks](evidence/tests-t2-image.txt) |
| dcmjpls | 0 | 2 of 2 | [our checks](evidence/tests-t2-image.txt) |
