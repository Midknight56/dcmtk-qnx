# Build and run

| Item | Value |
| --- | --- |
| Development kit | QNX Software Development Platform 8.0 at `~/qnx800` |
| Target | QNX 8.0 Quick Start Target Image for x86_64, with the boot image and raw disk |
| Host | Ubuntu 24.04 in WSL with systemd and access to `/dev/kvm` |
| Emulator and archive | QEMU 8.2.2 and Orthanc 1.12.2, checked on the host |
| Build tools | Git, Make, GCC and G++, CMake 3.28.3 and Ninja 1.11.1 |
| Other host tools | Python 3.12.3, DCMTK, OpenSSL, curl, OpenSSH and sshpass |
| Guest helper | `tools/qvm` in this repository. The scripts call it from there, so there is nothing to install. It needs `qemu-system-x86 qemu-utils sshpass python3-pil`. |

## Steps

1. Install the development kit and prepare the target image with the [QSTI codelab for WSL](https://qnx.github.io/codelabs/docs/qsti-qemu-on-wsl/). Skip its network bridge setup. In its QEMU launch command, replace the `-netdev bridge` option and its value with `-netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22` and set `-display none`, as the [hands on guide](codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md) says. Install the guest helper's packages: `sudo apt install qemu-system-x86 qemu-utils sshpass python3-pil`. The guest helper reads `~/qsti/qemu/output` by default. Set `QVM_IMG` to the image output folder if it lives elsewhere. Install the host archive and tools: `sudo apt install orthanc dcmtk openssl curl openssh-client`. On Ubuntu 24.04 this gives Orthanc 1.12.2 (`dpkg-query -W orthanc` printed `orthanc 1.12.2+dfsg-1build4` on the test host).
2. The guest helper reaches each guest over SSH. It uses systemd when the account has passwordless sudo, and otherwise runs QEMU in the background without root. It uses KVM when `/dev/kvm` is usable and runs slower without it. The power cut test pulls the guest's power with the guest helper and needs no root.
3. In Bash, open the root of a fresh clone and follow [Run it](README.md#run-it). The gate fetches the pinned source, builds the programs and starts and stops its own guests.

The gate prints the results and saves its tables under `evidence/`. It prints the log folder at the start. The logs and build files stay under `DCMTK_GATE_WORK`.
