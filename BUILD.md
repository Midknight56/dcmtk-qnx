# Build and run

| Item | Value |
| --- | --- |
| Development kit | QNX Software Development Platform 8.0 at `~/qnx800` |
| Target | QNX 8.0 Quick Start Target Image for x86_64, with the boot image and raw disk |
| Host | Ubuntu 24.04 in WSL with systemd and access to `/dev/kvm` |
| Emulator and archive | QEMU 8.2.2 and Orthanc 1.12.2, checked on the host |
| Build tools | Git, Make, GCC and G++, CMake 3.28.3 and Ninja 1.11.1 |
| Other host tools | Python 3.12.3, DCMTK, OpenSSL, curl, OpenSSH and sshpass |
| Guest helper | `qvm` on `PATH`. Use the copy supplied with the test environment. It has no version command. |

## Steps

1. Install the development kit and prepare the target image. The guest helper reads `~/qsti/qemu/output` by default. Set `QVM_IMG` to the image output folder if it lives elsewhere.
2. Make sure the guest helper can reach the image over SSH and manage guest services through systemd. The power cut test needs permission to signal its own guest service through `sudo -n`.
3. In Bash, open the root of a fresh clone and follow [Run it](README.md#run-it). The gate fetches the pinned source, builds the programs and starts and stops its own guests.

The gate prints the results and saves its tables under `evidence/`. It prints the log folder at the start. The logs and build files stay under `DCMTK_GATE_WORK`.
