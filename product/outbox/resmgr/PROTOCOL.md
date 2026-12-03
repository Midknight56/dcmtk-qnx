# DICOM outbox device

`dicom-outboxd` registers `/dev/dicom/outbox`. The capture station runs as `qnxuser`. The device has owner `root`, the primary group of `qnxuser`, and mode `0664`. Only clients in that group can write. Anyone can read the job status. The daemon runs as `qnxuser` after it registers the device. Keep the queue directory private to that account.

## Submit an object

Open the device for writing. Send one UTF8 JSON object followed by one newline in a single `write()` call. The whole record can be up to 65536 bytes. A writer can send more records with separate calls.

```json
{"id":"2.25.1832277004615787123.200001","file_path":"/data/capture/scan.dcm","tag_text":"{\"00100010\":\"Fixture^Test\"}"}
```

`id` is the SOP Instance UID [the permanent image ID]. It must match the ID in the DICOM file. `file_path` is an absolute path to a finished regular file that `qnxuser` can read. The final path entry must be a file. `tag_text` is a JSON string that contains the confirmed tags as a JSON object. Each tag key has eight uppercase hex digits. Each value is a string.

Keep the source file intact until the call returns. The daemon copies it and checks the ID on that copy. The full byte count confirms that the private copy and job are durable. A repeated ID with the same file bytes and tag text returns success with one job. A repeated ID with different file bytes or tag text returns `EEXIST`. An invalid record returns `EINVAL`. A record over the limit returns `EMSGSIZE`. A caller outside the capture group receives `EACCES` when attempting to write.

## Receive completion events

Open the device for writing. Create a private pulse channel [a local receiver for short messages] and attach a side channel connection to it. Set up a `struct sigevent` with `SIGEV_PULSE_INIT` and the code `dicom::device::completion_code`. Set `SIGEV_FLAG_SIVAL_INT` and call `SIGEV_MAKE_UPDATEABLE` so the outbox can supply an integer value. Call `MsgRegisterEvent` with the open device file descriptor to let this server deliver the event.

Pass a `dicom::device::CompletionRequest` to `devctl` with command `dicom::device::register_completion`. The definitions are in `events.h`. Set `number` to zero on input. Success returns a positive job number. Submit one job on the same open handle and match that number to the image ID. A second registration on the same handle returns `EALREADY`. A different image ID on a handle bound to a job returns `EBUSY`. The outbox allows 256 concurrent registrations and returns `EAGAIN` when full.

The daemon calls `MsgDeliverEvent` after saving each outcome. A positive number means `sent`. Its negative means `failed`. An open handle can receive another event after a failed attempt. A new registration submitting an already sent job gets a `sent` pulse on a successful repeat write. Closing the handle releases its registration. The station waits on its channel with `MsgReceivePulse`. It prints the outcome as it arrives. It waits for the first outcome for up to 30 seconds by default. `--wait-for-retry` waits for `sent` for up to 90 seconds and prints any failures along the way. The outbox keeps pending work after the station exits.

Sources for the native calls are the [QNX event registration reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgregisterevent.html) and [QNX event delivery reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgdeliverevent.html).

## Read the status

Open the device for reading. Its first read takes a snapshot [a fixed view] of the queue. It returns one line per job in ID order. Each line has the ID, state and attempt count, separated by spaces. Read to the end. Open the device again for a new snapshot.

```text
2.25.1832277004615787123.200001 queued 0
2.25.1832277004615787123.200002 sent 1
```

States are `queued`, `sending`, `sent` and `failed`. The sender runs in a separate thread with lower priority. It claims one job at a time and uses DCMTK `storescu` to send it. It records accepted stores and retries failed attempts after ten seconds. Startup recovers the queue before accepting work. `--queue-only` accepts and lists jobs while transfers are paused.

The sender can lose a reply after the archive has stored the object. A retry sends the same instance ID. Use an archive that stores only one copy per instance ID.

## Build and run

Run the build in WSL [Linux on Windows] from the repository root. It uses the QNX x86_64 DCMTK build with static libraries. The default build directory is `~/build/dcmtk-qnx/port-c/build`. Set `DCMTK_BUILD_DIR` to use another build directory.

```bash
source ~/qnx800/qnxsdp-env.sh
mkdir -p "$HOME/build/dcmtk-qnx/outbox"
bash product/outbox/resmgr/build.sh "$HOME/build/dcmtk-qnx/outbox/dicom-outboxd"
```

On the guest, put `dicom-outboxd`, `storescu` and the DICOM dictionary at the paths passed below. The queue parent must already exist and allow `qnxuser` to create the queue. Use a `qnx6` volume with disk sync enabled. An administrator can start the daemon when path registration requires that permission. It switches to `qnxuser` and limits its process abilities before it opens the queue or reads objects. See the [boot setup](../boot/README.md) to start it from the image.

```sh
DCMDICTPATH=/data/outbox/dicom.dic /data/outbox/dicom-outboxd \
  --queue /data/outbox/queue --storescu /data/outbox/storescu \
  --plain 10.0.2.2 4242 ARCHIVE
```

`--plain` is for the local demo archive. For TLS [an encrypted connection], use `--tls CA CERT KEY` in its place. Supply absolute paths to trust, client certificate and client key files in PEM format. Use an unencrypted key file readable only to the daemon account. The sender requires a trusted peer certificate. Give the host, port and archive AE title [the archive name used by DICOM] after the transport option. The calling AE title is `SCANSTATION`.

## Test on a fresh guest

Run this one command from the repository root in WSL. The test starts the host demo archive, builds the daemon and guest test client, and stops the guest and demo afterward.

```bash
source ~/qnx800/qnxsdp-env.sh && python3 product/outbox/tests/resmgr/test.py
```
