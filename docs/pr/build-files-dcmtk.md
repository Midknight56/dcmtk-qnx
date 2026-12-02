# dcmtk: add build files

Adds build files for DCMTK 3.7.1 at commit `108acdae424d6999b2e398243938d8c563315ecf`. The recipe builds for `x86_64` and `aarch64`. It packages static libraries, public headers, command line tools, data files and the upstream copyright notice. It includes image, network, encryption, archive and worklist support. It uses OpenSSL from the target kit.

The build enables QNX declarations, links the socket library and uses recorded answers for configuration probes. The patches avoid a host name lookup when creating identifiers and move a test array off the stack. They fix decimal parsing and formatting, respect the test runner's log level and guard the optional `SA_RESTART` flag in `storescp`.

The base suites passed all 79 `ofstd`, 57 `oficonv` and 139 `dcmdata` cases on the `x86_64` guest. The network suites passed all 42 `dcmnet`, 2 `dcmtls`, 7 `dcmqrdb` and 3 `dcmwlm` cases. The port's image checks passed for `dcmimgle`, `dcmimage`, `dcmjpeg` and `dcmjpls`.

The package test checked both architectures. On the `x86_64` guest it read a test order and checked echo responses and child process exit in fork mode.

> T7 PASS: both packages checked and the x86_64 guest read the order and completed single process and fork echoes

The recipe repository uses the BSD 3 clause licence. The package includes DCMTK's own copyright notice.

## Open for the owner

Confirm the file layout for submission. The recipe currently reads the source fetch script, patches and build settings from shared paths in our repository. The target repository puts each port under `ports/`.

Decide whether to include a workflow that builds the port on GitHub. All three reviewed port changes added one. Decide whether to add the DCMTK row to the target README port table in the same change.

<!--
Format: no pull request template or CONTRIBUTING file in qnx-ports/build-files or qnx-ports/.github.
Title and body follow the plain format used by qnx-ports/build-files pull requests 319, 309 and 306.
Sources:
evidence/fetch.txt: upstream version and commit.
build-files/ports/dcmtk/README.md and common.mk: package contents, target architectures, modules and OpenSSL.
PORTING.md: patch and build setting rationale.
evidence/tests-t2-base.txt, evidence/tests-t2-network.txt and evidence/tests-t2-image.txt: suite and image results.
evidence/tests-t7.txt and build-files/ports/dcmtk/test-t7.sh: package result and guest checks.
LICENSE: recipe repository licence.
build-files/ports/dcmtk/common.mk and qnx.nto.toolchain.cmake: shared paths.
-->
