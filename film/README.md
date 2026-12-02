# Scan station film

The five clips in [the film folder](../evidence/film/) run for 58 seconds and have no audio. Play them in number order. The caption file uses the combined clip times. The three stills come from the encoded clips.

The first four clips use a real scan station session. Operator input is scripted. The worklist returns two chart orders. The operator selects the second order and corrects its fields. The archive is read back to confirm the stored fields and chart pixels. The archive is then stopped and restarted. The outbox retries the waiting image, and the archive records one new receipt. The last clip uses the [lane lead's recorded gate results](../evidence/gate-lead-20261202-repo-qvm.md). The capture does not rerun the full gate.

## Run

Run the commands from the checkout in the Linux build environment. Install the video, text recognition and image packages listed below. For capture, use the guest kit and host services required by the station gate. The capture uses a private guest and closes it when finished. No window opens.

```sh
sudo apt-get install ffmpeg tesseract-ocr tesseract-ocr-eng python3-pil fonts-dejavu-core
bash film/make.sh capture l5-sol-a-1
bash film/make.sh check
bash film/make.sh plant
```

Set `DCMTK_BUILD_DIR` to reuse a compatible station gate build with `bin/storescu`. Without it the script builds the station modules in a temporary folder on the Linux disk. Set `FILM_TOOLS` if the media packages are already unpacked under a private package directory.

The checker reads the video at each scene change and at two second intervals. It reads the caption directly from the picture and matches it to the caption file. It checks that the first clip shows the selected order and compares each still pixel for pixel. The last command plants a blocked word on one frame in a temporary copy and requires the checker to reject it.

The check receipts are [before](check-before.txt), [after](check-after.txt) and [planted word](check-planted.txt).

The [capture receipt](live-run.txt) records the archive checks and guest cleanup.
