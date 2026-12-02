# Body part suggestions

The capture station can show a picture suggestion beside the order's patient name and study description. The station only writes Body Part Examined (0018,0015) after the operator enters `confirm`. The model can be wrong. The operator checks the suggestion before the station saves or sends the file.

Enter `reject` to replace the fields. When a picture suggestion was shown, enter a body part code or leave that field blank. Check the new values and enter `confirm`. Enter `cancel` to leave without a file or queue entry. When the station has no suggestion, the normal order review is available.

## Model

OrganScan by VectorSense uses Apache 2.0. The model file is 2,857,382 bytes. The SHA256 [file checksum] below identifies the exact file.

```text
ef4822e3c98bea0a68bec3a261c33470c09387cd14490c0174fd9aea185c1dd3
```

[Model download](https://huggingface.co/vectorsense/organscan/resolve/155c24dbc25663b20415988796bbb830eb0a90b0/model.int8.onnx) · [Model card and licence](https://huggingface.co/vectorsense/organscan) · [Training data credits](https://huggingface.co/vectorsense/organscan/blob/155c24dbc25663b20415988796bbb830eb0a90b0/ATTRIBUTION.md)

The model runs on the Linux host. The kit used for the guest has no copy of the model reader. A local socket [connection on the same machine] carries the bitmap to the host through an SSH tunnel [encrypted guest connection]. The station sends the bitmap bytes without the order fields or file path. The host and tunnel listeners bind to loopback [the address for local connections].

The host accepts at most 16 MiB of bitmap data. The station gives the local request three seconds. The model returns an empty reply or one value followed by a newline. The station accepts only `ABDOMEN`, `CHEST`, `HEAD`, `NECK`, and `PELVIS`. The host uses the highest region score and the model's balanced threshold of 0.55. If the highest score is for a region outside this list, the host gives no suggestion. The model costs $0 per use. It needs no service account, key, or internet access.

[Supported model reader packages](https://onnxruntime.ai/docs/install/) · [DICOM body part terms](https://dicom.nema.org/medical/dicom/current/output/chtml/part16/chapter_L.html)

## Run

Run from the repository root on the host. Installation and model download are one time steps. Keep the model and packages outside the repository.

```sh
work="$HOME/lane5/l5-11-k"
mkdir -p "$work/model"
python3 -m venv "$work/.venv"
"$work/.venv/bin/python" -m pip install numpy onnxruntime pillow
curl -fL -o "$work/model/model.int8.onnx" https://huggingface.co/vectorsense/organscan/resolve/155c24dbc25663b20415988796bbb830eb0a90b0/model.int8.onnx
"$work/.venv/bin/python" product/tagger/serve.py "$work/model/model.int8.onnx"
```

With the guest running, open the tunnel in a second host shell. Replace `GUEST` with the guest name.

```sh
qvm ssh GUEST -o ExitOnForwardFailure=yes -NT -R 127.0.0.1:19191:127.0.0.1:19191
```

Set `SCANSTATION_TAGGER_PORT=19191` on the guest before running the usual capture command. Leaving it unset uses the normal order review. Stop the tunnel and the host listener when done.

## Checks

The test sends fixed replies across the same local connection used by the model. It checks what the operator sees and what arrives at the archive.

```sh
source ~/qnx800/qnxsdp-env.sh
python3 -u product/scanstation/tests/t6-tagger.py
```

For the optional model run, use the installed packages and set the model file path.

```sh
work="$HOME/lane5/l5-11-k"
TAGGER_MODEL="$work/model/model.int8.onnx" "$work/.venv/bin/python" -u product/scanstation/tests/t6-tagger.py
```

OrganScan gave the right suggestion on 2 of 3 fictional pictures drawn by `samples.py`. These pictures contain no patient data.

| Picture | Expected | Suggested |
| --- | --- | --- |
| Chest | CHEST | CHEST |
| Abdomen | ABDOMEN | CHEST |
| Head | HEAD | HEAD |

Before the station change, the test reported `Valid picture proposal was not shown`. After the change, the archive received `CHEST` after confirmation and `WRIST` after the operator replaced the suggestion. Unknown, empty and malformed replies left the body part field absent. The original capture test also passed. The logs are in `~/lane5/l5-11-k/` as `before.log`, `after.log`, and `t6-regression.log`.
