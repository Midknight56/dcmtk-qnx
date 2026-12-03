# Scan Relay

DCMTK on QNX 8.0 brings DICOM medical image transfer to a scan station with an outbox that retries when the archive returns. [Target setup](evidence/first-checks/11-C2.md)

## Judging criteria at a glance

**Technological Implementation.** The port passed 275 of 275 base tests, 6 of 6 image checks and 54 of 54 network tests. The build recipe checked 2 packages. [Fresh test report](evidence/gate-20261203-pair.md) · [Port changes](PORTING.md) · [Package checks](evidence/tests-t7.txt)

**Design.** The scan station is a terminal tool on the QNX device. Each step asks one question and names the answers it takes: choose an order, review the image fields, then confirm, reject or cancel. [Station screen](film/02-confirm-frame.png) The operator can check the send status after submitting. The 3 session checks cover cancellation, a missing picture and delivery with the chosen order, confirmed fields and matching pixels. [Fresh test report](evidence/gate-20261203-pair.md) · [Session check](product/scanstation/tests/t6.py) · [Hands on guide](codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md)

**Potential Impact.** The user is the radiographer at a scan station, in a hospital room or a mobile unit, and the device maker who builds that station. England alone reported 49.9 million imaging tests in the year to March 2025, and each image must reach the archive. When the network is down, devices cannot send images by themselves and staff move them by hand on external storage, which the device makers' own trade body says risks data integrity. Scan Relay keeps each image in a durable queue on the station and sends it when the archive is back. After staged power and network cuts, 1000 of 1000 objects went through the QNX device `/dev/dicom/outbox` to the test archive, with distinct IDs and matching contents. While the outbox retried sends to an offline archive, a capture test program that stands in for the station's image capture, copying 1 MiB every 10 ms, met 29985 of 30000 frame deadlines at 100 frames a second, at its normal priority 20. In the same run, with the same guest and two extra load threads at priority 11, it met 14986 of 15000 (99.9 %) at priority 20 and 9000 of 15000 (60.0 %) at priority 8. 4 to 5 guests were active, counting the test's own. An earlier control in another run, with 5 to 11 guests active, met 35806 of 60000 (59.7 %). All are our own loop in QEMU. [Capture test](evidence/tests-capture.txt) · [Control run](evidence/tests-capture-before.txt) · [Sources](docs/research/user-and-problem.md) · [Fresh test report](evidence/gate-20261203-pair.md) · [Recovery log](evidence/tests-t5.txt) · [DICOM storage](https://dicom.nema.org/medical/dicom/current/output/chtml/part04/chapter_B.html) · [DICOM worklists](https://dicom.nema.org/medical/dicom/current/output/chtml/part04/chapter_K.html) · [QNX porting guide](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.qpg/topic/port_Intro.html)

**Innovation & AI Creativity.** An optional model on the host can suggest a body part from the picture. The operator can confirm it, replace it or cancel before the station hands the image to the QNX outbox. The station can continue without a suggestion. The 4 tagger checks use fixed replies. On the QNX side, the station learns each result from a pulse [a short QNX message that never blocks the sender] instead of reading the status again and again: 20 images gave 20 first outcomes, 5 retry outcomes and 0 status polls. The outbox starts at boot, runs as `qnxuser` and refuses other users. [Event test](evidence/tests-events.txt) · [Boot test](evidence/tests-boot.txt) · [Fresh test report](evidence/gate-20261203-pair.md) · [Suggestion check](product/scanstation/tests/t6-tagger.py) · [Model setup](product/tagger/README.md)

## In short

Imaging teams need to match a picture to an order and deliver it even when the archive goes offline. The station reads a worklist, lets the operator review the image fields and saves the send job to disk. The outbox runs as a QNX device service. The station can hand off a job and check its status while the service manages delivery. In gate row T8, under the same extra load in the same run, the capture loop met 99.9 % of its deadlines at its normal priority and 60.0 % at a low priority while the outbox retried, in QEMU. [Capture test](evidence/tests-capture.txt)

## Try the station

Set up the development kit and host tools from [BUILD.md](BUILD.md), then run one command in a fresh clone:

```bash
bash scripts/try-station.sh
```

It builds the station, starts the local worklist, archive and viewer, starts one QNX guest with the outbox device service, and opens a `QNX>` prompt. Then type:

* `./capture first.dcm`, then `1` to pick the PHANTOM001 order.
* Read the fields it shows, then type `confirm` (or `reject` to type your own, or `cancel`).
* `./scanstation status` shows the job as `sent 1` ([a full run](evidence/tests-try-station.txt)). The viewer at http://127.0.0.1:8088 shows the stored image.
* `exit` stops the guest and the local services.

The screen at the confirm step looks like [this](film/02-confirm-frame.png).

## Run it

Start in a fresh clone in Bash with the development kit, the guest helper's packages and the independent host archive set up as listed in [BUILD.md](BUILD.md). The guest helper is [tools/qvm](tools/qvm) in this repository. Use an empty folder on the Linux disk outside the clone for `DCMTK_GATE_WORK`. The gate [full test run] starts and stops its own guests.

```bash
source ~/qnx800/qnxsdp-env.sh || exit 1
DCMTK_GATE_WORK=$(mktemp -d "$HOME/dcmtk.XXXXXXXX") || exit 1
export DCMTK_GATE_WORK
export GUEST_PREFIX="dicom-$$"
export SKELETON_MACHINE="${GUEST_PREFIX}-echo"
unset DCMTK_BUILD_ROOT DCMTK_SOURCE_DIR
bash scripts/gate.sh
```

## Check it

| Claim | Where to look |
| --- | --- |
| Full test results from a fresh clone | `evidence/gate-20261203-pair.md` |
| Port changes and module results | `PORTING.md` |
| Network exchanges and delivery to an independent archive | `evidence/tests-t4.txt` |
| Outbox recovery after power and network cuts | `evidence/tests-t5.txt` |
| Operator session, confirmed fields and matching pixels | `evidence/tests-t6.txt`, from `product/scanstation/tests/t6.py` |
| Send status checked after submitting | `evidence/tests-t6.txt`, the line `PASS: Status ... sent 1` |
| Operator control over body part suggestions | `evidence/tests-t6-tagger.txt`, from `product/scanstation/tests/t6-tagger.py` |
| Package contents and echo checks | `evidence/tests-t7.txt` |
| Results as pulses, with no status polls | `evidence/tests-events.txt` |
| Outbox start at boot as `qnxuser` | `evidence/tests-boot.txt` |
| Walkthrough for direct delivery and retry | `codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md` |

## Honest limits

The QNX runtime tests ran only in QEMU on an x86_64 host. All reported times are elapsed test times from the virtual machine setup. The Arm package was built and inspected. The gate uses made up images and fixed suggestion replies. Capture deadlines are measured only for the entry's own capture test program in QEMU, a stand in for real image capture hardware, in gate row T8. The low priority control in the same run is the like for like comparison. The older saved control ran under different guest counts and is kept as history. Physical devices, clinical use and model accuracy are untested.

## Open source

We sent the five DCMTK fixes from `patches/` back to the DCMTK project as pull requests, based on current DCMTK master:

* [storescp: set SA_RESTART only where the platform defines it](https://github.com/DCMTK/dcmtk/pull/171)
* [dcmdata tests: keep the sequence insert item pointers on the heap](https://github.com/DCMTK/dcmtk/pull/172)
* [dcmtls tests: let the TLS SCU/SCP tests use the test runner log level](https://github.com/DCMTK/dcmtk/pull/173)
* [dcmdata: use a link layer address for the UID host identifier on QNX](https://github.com/DCMTK/dcmtk/pull/174)
* [ofstd: fix double conversion in OFStandard::atof() and ftoa() on QNX](https://github.com/DCMTK/dcmtk/pull/175)

## Licence

The repository uses the [BSD licence with three clauses](LICENSE).
