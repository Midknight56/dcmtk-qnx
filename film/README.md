# Scan station film

Play the six [clips](../evidence/film/) in number order after capture. They run for 72 seconds and have no audio. The first five clips show a live run of the QNX scan station and its hospital archive viewer. Operator input and page refreshes are scripted. The terminal recording preserves the guest output and the time between actions. The capture makes a separate worklist with phantom names. The operator rejects the proposed name and confirms the corrected fields.

The browser captures the empty viewer and the confirmed chart as it arrives. The full page fits in the archive clip, including Refresh. During recovery the page holds the first chart while the station shows the queued image. The new chart appears after the archive returns. The archive receipt count increases from one to two. Both stored charts have the confirmed fields and the original pixels.

The fifth clip shows the real model running on the host. It suggests CHEST for an abdomen picture, which is wrong. The operator checks the suggestion, rejects it, keeps the name and study text, then confirms ABDOMEN. The capture checks that the model received only the bitmap and that the archive stored the corrected fields.

The last clip uses the [recorded check results](../evidence/gate-20261203-pair.md) of the gate at 820f8d3, including the same run capture pair. The film capture does not run the full set of checks.

## Make and check the film

Run from the checkout in the Linux build environment. Use the guest kit, media tools, and host services used by the station checks. The browser needs its hidden browser build in the local cache. The commands open no window and play no sound.

```sh
sudo apt-get install ffmpeg tesseract-ocr tesseract-ocr-eng asciinema python3-pil python3-pexpect python3-pyte fonts-dejavu-core python3-venv
python3 -m venv --system-site-packages ~/.venvs/station-film
~/.venvs/station-film/bin/python -m pip install playwright
~/.venvs/station-film/bin/python -m playwright install chromium
FILM_PYTHON=~/.venvs/station-film/bin/python bash film/make.sh capture dcmtk-g4
bash film/make.sh check
bash film/make.sh plant
```

Set `DCMTK_BUILD_DIR` to reuse a compatible station build with `bin/storescu`. Without it the script builds the needed modules in a temporary Linux folder. Set `FILM_CHROMIUM` to use an existing compatible executable from the browser cache.

Set `FILM_TAGGER_MODEL` and `FILM_TAGGER_PYTHON` to use the installed model and its Python environment. The defaults are `~/build/dcmtk-qnx/11-k/model/model.int8.onnx` and `~/build/dcmtk-qnx/11-k/.venv/bin/python`. The [tagger setup](../product/tagger/README.md) describes the install.

The [source list](../evidence/film/sources.json) ties each live clip to its original recording. The checker reads every frame, reuses the text read for identical frames, and compares the visible captions with the timed caption file. It also compares the three stills with the clips. The planted word check inserts one word on a single frame in a temporary copy.

The [confirmation review frame](02-confirm-frame.png) shows the proposed and corrected names together.

The check outputs are [before](check-before.txt), [after](check-after.txt) and [planted word](check-planted.txt). The [plant check before the fix](plant-before.txt) shows that the old word list missed the planted word. The [capture receipt](live-run.txt) shows the archive counts and shutdown.
