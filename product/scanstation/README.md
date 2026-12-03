# Capture station

The station lists orders for its configured station name. The operator picks an order and reviews the patient name and study description. The chosen order supplies the patient ID, accession number [the order ID], study ID and scheduled step ID.

## Build

Run from the repository root in WSL [Linux on Windows]. Use the guest DCMTK build [the medical image toolkit]. Set `DCMTK_BUILD_DIR` if the build is outside `~/build/dcmtk-qnx/port-c/build`.

```bash
source ~/qnx800/qnxsdp-env.sh
mkdir -p ~/build/dcmtk-qnx/port-g
bash product/scanstation/build.sh ~/build/dcmtk-qnx/port-g/scanstation
```

## Capture

Put the program, the DCMTK dictionary and a BMP [bitmap picture] on the guest. Start the [outbox device](../outbox/resmgr/PROTOCOL.md) first. Run the station as `qnxuser`. Use a new absolute path for the output file in a private folder.

```sh
DCMDICTPATH=/data/capture/dicom.dic /data/capture/scanstation capture \
  10.0.2.2 11113 SCANSTATION WORKLIST /data/capture/phantom.bmp /data/capture/scan.dcm
/data/capture/scanstation status
```

Enter the number beside an order. Enter `reject` to replace both proposed fields. The station shows the new values for review. Use printable ASCII [basic text characters] for both fields. Enter `confirm` to save the picture as a DICOM [medical image] file and submit it. The station prints the image ID after the device accepts the job. The status command shows the job state and attempt count.

Enter `cancel` at the order or tag review prompt to end the session. End of input also cancels. Cancellation creates no file or job.

## Test

The T6 test starts its own worklist, archive and guest. It checks cancellation, a missing picture and a completed session. It verifies the chosen order, final tags and picture pixels at the archive. It shuts down its guest and host services when done.

```bash
source ~/qnx800/qnxsdp-env.sh
python3 -u product/scanstation/tests/t6.py
```
