# Scan Relay

Send medical images from a QNX scan station. Match each image to an order, review its fields and keep delivery queued until the archive returns.
<!-- 144 characters -->

## Judging criteria at a glance

**Technological Implementation.** The DCMTK port passed 275 base tests on a QNX guest. [Check it](../../evidence/gate-20261203-pair.md)

**Design.** The operator can choose an order, review its fields and confirm or cancel. The 3 session checks cover cancellation, a missing picture and delivery with the chosen order and matching pixels. [Check it](../../evidence/gate-20261203-pair.md)

**Potential Impact.** For the radiographer at a scan station, in a hospital or a mobile unit. England alone reported nearly fifty million imaging tests in one year, and when the network is down staff move images by hand. Scan Relay queues each send on the station until the archive is back. After staged power and network cuts, the archive held 1000 images with distinct IDs and matching contents. While the outbox retried, a capture test program that stands in for image capture (it copies 1 MiB every 10 ms) met 99.9 % of its 100 frames a second deadlines in QEMU under two extra load threads. In the same run, with the same load, the loop at a low priority met 60.0 %. [Check it](../../evidence/tests-t5.txt) · [Capture test](../../evidence/tests-capture.txt) · [Control run](../../evidence/tests-capture-before.txt) · [Sources](../research/user-and-problem.md)

**Innovation & AI Creativity.** An optional AI model on the host suggests a body part from the picture. The operator can accept it, correct it or cancel. The 4 checks cover how the station handles suggestions and what it does when none arrives. [Check it](../../evidence/gate-20261203-pair.md)

## In short

DICOM is a standard for medical images and their transfer. The scan station pulls imaging orders from a worklist and lets the operator confirm the image fields. A disk queue keeps the job and retries delivery when the archive returns.

## What it does

The operator picks an order and reviews the fields that will travel with the image. After confirmation, the station hands a copy to the outbox. The operator can look up the send status while the outbox handles delivery. The viewer shows what the archive received. [Station design](../../DESIGN.md)

## How it was built

We ported DCMTK, a toolkit for reading and sending DICOM images. The build uses qcc, the QNX C compiler, and links the QNX socket library for network calls. [cmake/qnx.toolchain.cmake](../../cmake/qnx.toolchain.cmake)

A QNX resource manager gives local programs a device file, `/dev/dicom/outbox`. Programs write a job to it and read back its status. The service saves a copy before it accepts the job. [product/outbox/resmgr/daemon.cpp](../../product/outbox/resmgr/daemon.cpp) · [product/outbox/README.md](../../product/outbox/README.md)

## Challenges

Image ID generation could stall on a host name lookup. The patch derives the host part of the ID from a local network interface address. A decimal conversion could turn a valid large value into infinity. The patch reads the value with more precision before rounding. [Port notes](../../PORTING.md)

Runtime checks ran in a virtual machine with made up images and fixed suggestion replies. The power cut test used a separate test protocol. Other checks cover DICOM delivery. [Test limits](../../README.md#honest-limits) · [Recovery test setup](../../product/outbox/README.md#t5)

## What we learned

Keep the same image ID across retries so the archive can match another send to the original image. Save the job before reporting that it has been accepted. [Queue design](../../DESIGN.md)

## What is next

Open the build recipe pull request after review. Run the station and outbox on physical devices and measure whether image capture meets its deadlines while the outbox retries. [Recipe draft](../pr/build-files-dcmtk.md) · [Test limits](../../README.md#honest-limits)

## Built with

- QNX
- DCMTK
- DICOM
- C++
- OpenSSL

## Upstream project URL

[DCMTK](https://github.com/DCMTK/dcmtk) · [Source fetch script](../../scripts/fetch-upstream.sh)

## Pull request URL

Pull request URLs, five fixes sent to DCMTK:

* https://github.com/DCMTK/dcmtk/pull/171
* https://github.com/DCMTK/dcmtk/pull/172
* https://github.com/DCMTK/dcmtk/pull/173
* https://github.com/DCMTK/dcmtk/pull/174
* https://github.com/DCMTK/dcmtk/pull/175

## Codelab

[`codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md`](../../codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md)

## Video guide

- 0:00 Pick a chart order from the worklist. [Caption](../../evidence/film/captions.srt)
- 0:10 Review, correct and confirm the image fields. [Caption](../../evidence/film/captions.srt)
- 0:25 The archive receives the confirmed image. [Caption](../../evidence/film/captions.srt)
- 0:35 The queued image arrives once when the archive returns. [Caption](../../evidence/film/captions.srt)
- 0:52 The model suggests CHEST. The operator corrects it to ABDOMEN. [Caption](../../evidence/film/captions.srt)
- 1:02 Every gate check passes on a fresh clone. [Caption](../../evidence/film/captions.srt)
