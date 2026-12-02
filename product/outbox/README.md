# Disk queue

The rule is “never lost, never doubled”. Success means one stored DICOM instance per accepted job. Its SOP Instance UID [the permanent identifier of the image] is the job id. A retry keeps the same bytes and id.

## Device writes

Open `/dev/dicom/outbox` for writing. Send one UTF8 JSON object followed by a newline in one write. Its three string fields are `id`, `file_path` and `tag_text`. The last field contains a JSON object keyed by the eight uppercase hex digits of each DICOM tag. Each value is a string. The path is absolute and names a finished DICOM file the service can read. The id must match the instance UID in the file. The service checks the input and calls `Outbox::enqueue`. A full byte count means the job is durable. A repeated identical submission succeeds. Reusing an id with different content returns a conflict. A malformed record or incomplete write returns an error. No job is accepted on a short write.

## Disk layout

The service owns a queue directory on one filesystem. Each `jobs/<uid>/` directory holds `object.dcm`, `job.json` and, after archive acceptance, `reply.json`. The job record holds the fields in `outbox.h`. Times are whole UTC seconds. State names on disk are `queued`, `sending`, `sent` and `failed`. Keep the job id and its receipt after delivery.

For enqueue, build the complete job in a private temporary sibling directory. Sync each file and the temporary directory with `fsync`. Rename the directory into place under an exclusive queue lock and sync its parent before acknowledging the writer. Replace metadata and receipts by writing a temporary file, syncing it, renaming it and syncing its directory. Ignore incomplete temporary entries on recovery.

Take the oldest queued job or failed job whose retry time has arrived. Break ties by id. Persist the sending state and increment attempts under the lock before returning the job. On failure, save the retry time and failed state. On a successful store, sync the archive reply before marking the job sent. Recover before accepting claims. A durable reply wins over any other state. A sending job with no recorded reply returns to queued.

A cut can occur after the archive stores an image and before the sender records the reply. The sender cannot determine the outcome from its own disk. The archive must support lookup by instance UID or durable deduplication by UID. Reconcile ambiguous sends with that archive before resending, or retry against its deduplication contract. Test this cut explicitly. Count stored instances and accepted jobs separately from transmission attempts.
