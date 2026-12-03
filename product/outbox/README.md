# Disk queue

The rule is “never lost, never doubled”. Success means one stored DICOM instance per accepted job. Its SOP Instance UID [the permanent identifier of the image] is the job id. A retry keeps the same bytes and id.

## Device writes

Open `/dev/dicom/outbox` for writing. Send one UTF8 JSON object followed by a newline in one write. Its three string fields are `id`, `file_path` and `tag_text`. The last field contains a JSON object keyed by the eight uppercase hex digits of each DICOM tag. Each value is a string. The path is absolute and names a finished DICOM file the service can read. The id must match the instance UID in the file. The service checks the input and calls `Outbox::enqueue`. A full byte count means the job is durable. A repeated identical submission succeeds. Reusing an id with different content returns a conflict. A malformed record or incomplete write returns an error. No job is accepted on a short write.

## Disk layout

The service owns a queue directory on one filesystem. Each `jobs/<uid>/` directory holds `object.dcm`, `job.json` and, after archive acceptance, `reply.json`. The job record holds the fields in `outbox.h`. Times are whole UTC seconds. State names on disk are `queued`, `sending`, `sent` and `failed`. Keep the job id and its receipt after delivery.

For enqueue, build the complete job in a private temporary sibling directory. Sync each file and the temporary directory with `fsync`. Rename the directory into place under an exclusive queue lock and sync its parent before acknowledging the writer. Replace metadata and receipts by writing a temporary file, syncing it, renaming it and syncing its directory. Ignore incomplete temporary entries on recovery.

Take the oldest queued job or failed job whose retry time has arrived. Break ties by id. Persist the sending state and increment attempts under the lock before returning the job. On failure, save the retry time and failed state. On a successful store, sync the archive reply before marking the job sent. Recover before accepting claims. A durable reply wins over any other state. A sending job with no recorded reply returns to queued.

A cut can occur after the archive stores an image and before the sender records the reply. The sender cannot determine the outcome from its own disk. The archive must support lookup by instance UID or durable deduplication by UID. Reconcile ambiguous sends with that archive before resending, or retry against its deduplication contract. Test this cut explicitly. Count stored instances and accepted jobs separately from transmission attempts.

## Queue library

Compile `disk_outbox.cpp` and include `disk_outbox.h`. For a guest build, define `_QNX_SOURCE` [the switch that exposes the platform file calls]. Call `dicom::open_disk_outbox` with a directory whose parent already exists. Keep the directory private to the service. Call `recover` once at service startup before starting senders. Stop all senders before running recovery again.

Place the guest queue on a `qnx6` volume with disk sync enabled. For directory updates, the queue syncs the regular lock file on that volume. This commits a snapshot [a durable view of the whole volume]. [QNX snapshot guide](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.user_guide/topic/fsystems_QNX6_snapshots.html)

The stored `file_path` is relative to its job directory. The returned job has the absolute path. A receipt stores the archive response in the `archive_reply` string. An identical submission returns the original job. A content or tag conflict returns `EEXIST`.

## T5

Run this from the repository root in WSL [Linux on Windows].

```bash
source ~/qnx800/qnxsdp-env.sh
python3 product/outbox/tests/t5.py
```

T5 writes 1000 jobs to `/dev/dicom/outbox`. The daemon sends them with `storescu` to a host archive. The test cuts the network before acceptance. It kills the daemon after a device write. It cuts power after a claim and again after the archive stores the object but before its reply reaches the sender. It reuses the disk on restart and shuts down the guest at the end.

The test needs `storescp` on the host and permission to start a guest. It builds the guest sender on the first run. To use an existing guest build of DCMTK, set `DCMTK_BUILD_DIR`.

The archive keeps one copy per SOP Instance UID [the permanent ID of the image]. It compares every byte of each DICOM dataset [the image and its tags]. The file header is local to the source file. T5 also checks the final device state and attempt count for every job.

Run `python3 product/outbox/tests/resmgr/t5_archive_test.py` to check the archive on the host. It uses real DICOM stores and checks all three archive cut points. Add `--plant-fault` to check that a changed dataset byte causes a failure.

See the [T5 guest result](../../evidence/tests-t5.txt) and the [planted fault result](../../evidence/tests-t5-before.txt).

The capture test in `tests/capture/capture_loop.c` is a stand in for the station's image capture. It copies a 1 MiB frame every 10 ms on a timer pulse and counts each copy that ends late. It is not real capture hardware. See the [capture result](../../evidence/tests-capture.txt).
