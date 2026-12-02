# DCMTK port recipe

The package contains `dump2dcm`, `dcmdump`, the public DICOM dictionary and
the upstream copyright notice. The recipe uses the pinned DCMTK source,
repository patches and the checked probe answers in `cmake/`.

Run from a clean checkout in WSL [Linux on Windows]. Install Git, CMake,
Ninja, and the QNX 8 kit. Keep the work folder on the Linux disk.

```bash
source ~/qnx800/qnxsdp-env.sh
bash build-files/ports/dcmtk/build.sh x86_64 ~/lane5/l5-port-i/recipe
bash build-files/ports/dcmtk/build.sh aarch64 ~/lane5/l5-port-i/recipe
```

Find both archives in `~/lane5/l5-port-i/recipe/packages/`. Each archive
records its target and source revision in `BUILD-INFO`. Extract the
archive for your QNX target into a folder you own. Set the dictionary path
from that folder before using the tools.

```sh
export DCMDICTPATH="$PWD/share/dcmtk/dicom.dic"
bin/dcmdump input.dcm
```

## T7

T7 needs `readelf` and a running x86_64 guest [a virtual machine]. It builds
both archives in a fresh folder, checks the tool architecture and package
contents, then writes and reads a test order on the guest. The test prints
the work folder and saves the guest output there as `guest-dump.log`.

```bash
source ~/qnx800/qnxsdp-env.sh
mkdir -p ~/lane5/l5-port-i
qvm up l5-port-i-1 --mem 4G --cpus 8
bash build-files/ports/dcmtk/test-t7.sh l5-port-i-1 ~/lane5/l5-port-i
qvm down l5-port-i-1
```
