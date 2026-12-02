# Image checks for T2

Build `img2dcm`, `dcm2pnm`, `dcm2img`, `dcmcjpeg`, `dcmdjpeg`, `dcmcjpls`
and `dcmdjpls` for the host from the pinned DCMTK source. Build the same tools
except `img2dcm` for the guest, and include the guest `dcmdump` tool.
The `dcm2pnm` tool runs `dcm2img` from the same folder.
If the tools use an external dictionary or shared libraries, provide those
on the guest as for the other T2 suites.

Use an empty staging folder on the Linux disk. Run from the repository root.

```bash
bash tests/target/port-image/stage.sh "$host_bin" "$target_bin" "$suite_dir"
cp scripts/run-tests-on-target.sh "$suite_dir/"
tar -C "$suite_dir" -cf "$archive" .
qvm ssh "$machine" 'mkdir -p /tmp/dcmtk-image-tests'
qvm put "$machine" "$archive" /tmp/dcmtk-image-tests/
qvm ssh "$machine" "cd /tmp/dcmtk-image-tests && tar -xf $(basename "$archive") && sh run-tests-on-target.sh . --exhaustive dcmimgle dcmimage dcmjpeg dcmjpls"
```

The staging script renders the original chart and uses the host tools to
make the reference images. Each check verifies the guest output dimensions
and every sample, which is one grayscale or color value.

| Module | Checks | Maximum sample difference from reference |
| --- | --- | --- |
| `dcmimgle` | Rotate and invert the 256 × 256 grayscale chart | 0 |
| `dcmimage` | Crop an 83 × 59 color region | 0 |
| `dcmjpeg` | Encode and decode the 256 × 256 chart with lossless and baseline JPEG | 0 for lossless, 2 for baseline |
| `dcmjpls` | Encode and decode the 256 × 256 chart with both JPEG LS modes | 0 for lossless, 2 for near lossless |

The codec checks verify the compressed format using its DICOM transfer
syntax identifier. The host lossless checks also verify that the decoded
samples match the original image.
