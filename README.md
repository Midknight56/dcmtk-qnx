# DCMTK for QNX

DCMTK on QNX 8.0 brings DICOM medical image transfer to a scan station with an outbox that retries when the archive returns. [Target setup](evidence/first-checks/11-C2.md)

## Judging criteria at a glance

**Technological Implementation.** The port passed 275 of 275 base tests, 6 of 6 image checks and 54 of 54 network tests. The build recipe checked 2 packages. [Fresh test report](evidence/gate-lead-20261202-fresh.md) · [Port changes](PORTING.md) · [Package checks](evidence/tests-t7.txt)

**Design.** The scan station lets the operator choose an order, review the image fields and confirm or cancel. The operator can check the send status after submitting. The 3 session checks cover cancellation, a missing picture and delivery with the chosen order, confirmed fields and matching pixels. [Fresh test report](evidence/gate-lead-20261202-fresh.md) · [Session check](product/scanstation/tests/t6.py) · [Hands on guide](codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md)

**Potential Impact.** Medical imaging teams and device makers use DICOM to move images from scan stations to archives and use worklists to bring orders to operators. A real time base fits a device that needs predictable scheduling for time sensitive capture tasks while image transfers wait or retry. After simulated power and network cuts, the test archive held 1000 objects with distinct IDs and matching contents. [Fresh test report](evidence/gate-lead-20261202-fresh.md) · [Recovery log](evidence/tests-t5.txt) · [DICOM storage](https://dicom.nema.org/medical/dicom/current/output/chtml/part04/chapter_B.html) · [DICOM worklists](https://dicom.nema.org/medical/dicom/current/output/chtml/part04/chapter_K.html) · [QNX porting guide](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.qpg/topic/port_Intro.html)

**Innovation & AI Creativity.** An optional model on the host can suggest a body part from the picture. The operator can confirm it, replace it or cancel before the station hands the image to the QNX outbox. The station can continue without a suggestion. The 4 tagger checks use fixed replies. [Fresh test report](evidence/gate-lead-20261202-fresh.md) · [Suggestion check](product/scanstation/tests/t6-tagger.py) · [Model setup](product/tagger/README.md)

## In short

Imaging teams need to match a picture to an order and deliver it even when the archive goes offline. The station reads a worklist, lets the operator review the image fields and saves the send job to disk. The outbox runs as a QNX device service. The station can hand off a job and check its status while the service manages delivery. QNX provides the real time base for capture devices that need predictable scheduling.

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
| Full test results from a fresh clone | `evidence/gate-lead-20261202-fresh.md` |
| Port changes and module results | `PORTING.md` |
| Network exchanges and delivery to an independent archive | `evidence/tests-t4.txt` |
| Outbox recovery after power and network cuts | `evidence/tests-t5.txt` |
| Operator session, confirmed fields and matching pixels | `product/scanstation/tests/t6.py` |
| Operator control over body part suggestions | `product/scanstation/tests/t6-tagger.py` |
| Package contents and echo checks | `evidence/tests-t7.txt` |
| Walkthrough for direct delivery and retry | `codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md` |

## Honest limits

The QNX runtime tests ran only in QEMU on an x86_64 host. All reported times are elapsed test times from the virtual machine setup. The Arm package was built and inspected. The gate uses made up images and fixed suggestion replies. It leaves physical devices, clinical use, model accuracy and real time deadlines untested.

## Licence

The repository uses the [BSD licence with three clauses](LICENSE).
