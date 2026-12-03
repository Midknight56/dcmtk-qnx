# Scan Relay design

The capture station queries a hospital worklist, shows the order to the operator, wraps the confirmed tags and a test picture as a DICOM object, and writes it to `/dev/dicom/outbox`. The queue sends the object to an archive. The viewer reads the stored result. Other local programs use the same queue device.

## Decisions

Use a rendered test phantom and invented orders. Patient data is outside the demo. The operator confirms every tag proposal. The worklist uses DICOM C-FIND [an order query]. Production delivery uses C-STORE [an image store request] over TLS [an encrypted connection]. The foundation echo checks connectivity alone.

The queue owns the image before it acknowledges a write. A stable instance id links the job, archive record and receipt across retries. The archive must reconcile that id if its reply is lost. The film shows our viewer. A separate test uses an independent archive.

Fetch DCMTK at tag `DCMTK-3.7.1`. The fetch script checks the commit and applies the module patches in filename order. Keep the source and all build products on the Linux disk. Native configure supplies the target facts for the cross build.

## Layout

| Path | Purpose |
| --- | --- |
| `patches/`, `cmake/` | Module changes, compiler setup and native probe answers |
| `scripts/` | Source fetch, builds, guest launch and test gate |
| `product/outbox/` | Disk format and the queue device interface |
| `product/scanstation/` | The operator's terminal tool on the QNX device: worklist, confirmation, image creation and queue handoff |
| `tests/host/`, `tests/target/`, `evidence/` | Tests and results |
| `docs/wp/` | Work assignments |
| `product/tagger/` | Optional body part suggestion on the host |
| `product/viewer-page/`, `data/` | Hospital viewer page and the made up test pictures and orders |
| `build-files/ports/dcmtk/`, `codelab/` | Build recipe for the QNX ports collection and the hands on guide |

## Build

In WSL [Linux on Windows], use a checkout on the Linux disk under `~/build/dcmtk-qnx/foundation/`. Source `~/qnx800/qnxsdp-env.sh`. Start a named guest with 4 GB and 8 CPUs. Run `bash scripts/build.sh --machine NAME --modules "ofstd dcmdata echoscu"`. Omitting the module list builds all default targets. Shut down the named guest after the build. Configure and build output go to `evidence/`. The cached echo binary stays in `~/build/dcmtk-qnx/foundation/build/`.

Run `make -C tests/host test` for the host contracts. Run `bash scripts/skeleton.sh` for a fresh guest echo. Set `STORESCP` to use a specific host executable. Run `bash scripts/gate.sh` for the full table. Every row must pass. The latest full run is [evidence/gate-lead-20261202-repo-qvm.md](evidence/gate-lead-20261202-repo-qvm.md).
