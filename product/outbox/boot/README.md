# Start the outbox at boot

Install `outbox-start.sh`, `dicom-outboxd`, `storescu` and `dicom.dic` in a folder on the image's `qnx6` data volume [the disk that holds persistent files]. Use a folder owned by root, with mode `0755`. Keep its files owned by root. Make `dicom-outboxd` and `storescu` executable. Keep disk sync enabled on the volume.

For the QNX Quick Start Image, add this line to `local/snippets/post_start.custom` in the image project. It becomes part of `/system/etc/startup/post_startup.sh`, which runs after the data volume is mounted. Transfers need a network route to the archive. The outbox holds jobs until it can reach the archive. For another image, call the same script after mounting the data volume.

```sh
/bin/sh /data/dicom-outbox/outbox-start.sh /data/dicom-outbox --plain 10.0.2.2 4242 ARCHIVE
```

Replace the example address, port and archive name with the target archive. Use `--tls CA CERT KEY` in place of `--plain` for a protected connection. Use absolute file paths and keep the key readable only by `qnxuser`.

The script creates `queue` with mode `0700` and owner `qnxuser`. The daemon checks that it is on a `qnx6` volume. It registers the device, discards supplementary groups, and switches from root to `qnxuser` before reading any queued images. It uses `procmgr_ability` [process permission controls] to keep process creation and executable mappings for its normal operation. The device is owned by root, uses the primary group of `qnxuser`, and gives other accounts read access. The writer check requires capture group membership. Keep that group limited to station accounts.

The script waits for `/dev/dicom/outbox`. The log is in `outbox.log` beside the installed daemon. The [device protocol](../resmgr/PROTOCOL.md) describes submission and completion messages.

From the repository root in WSL [Linux on Windows], run the boot test with `python3 -Bu tests/target/boot/test.py`. It stages the hook on a private guest disk, boots that disk, and checks an accepted capture and an outsider's refused write. The host script check is `python3 -B tests/target/boot/host.py`.
