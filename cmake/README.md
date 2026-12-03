# DCMTK cross build

Run this from WSL with the QNX 8 kit and Ninja. The build fetches the
pinned DCMTK source and applies the repository patches. Each target gets
its own build folder on the Linux disk.

```bash
source ~/qnx800/qnxsdp-env.sh
export DCMTK_BUILD_ROOT="$HOME/build/dcmtk-qnx/port-d/build"
./scripts/build-cross.sh --arch x86_64 --modules 'ofstd_tests oficonv_tests dcmdata_tests'
./scripts/build-cross.sh --arch aarch64 --modules 'ofstd_tests oficonv_tests dcmdata_tests'
```

Omit the target list to build the full upstream project.
Put extra CMake settings after `--`. Use a new build folder for a clean
check. The default location is `${XDG_CACHE_HOME:-$HOME/.cache}/dcmtk-qnx`.
Set `DCMTK_SOURCE_DIR` to reuse the pinned source in an existing folder.

## Probe answers

| Setting | Source |
| --- | --- |
| `DCMTK_NO_TRY_RUN` | Cross build setting. The build host cannot run the target programs. |
| `DCMTK_ICONV_FLAGS_ANALYZED` | Native x86_64 check C1 ran `config/tests/iconv.cc`. The cache recorded `TRUE`. |
| `DCMTK_FIXED_ICONV_CONVERSION_FLAGS` | The same C1 check returned `AbortTranscodingOnIllegalSequence`. |
| `DCMTK_STDLIBC_ICONV_HAS_DEFAULT_ENCODING` | No value. C1 did not run `config/tests/lciconv.cc`. |

C1 recorded the result in [11-tryrun-native.txt](../evidence/first-checks/11-tryrun-native.txt).
Arm uses the bundled `oficonv` and leaves the external converter answers
unset. The default x86_64 build also uses bundled `oficonv`.

## T3

Build the three test programs natively on an x86_64 guest from the same
source and patches. Use Release, static libraries and bundled `oficonv`
on both sides. Use the same optional library settings on both sides.
For the native build, set `CMAKE_C_FLAGS` and `CMAKE_CXX_FLAGS` to
`-D_QNX_SOURCE`. Set `CMAKE_C_STANDARD_LIBRARIES` and
`CMAKE_CXX_STANDARD_LIBRARIES` to `-lsocket`.

Run the comparison from WSL while the guest is up. Pass the native
program folder on the guest and the cross program folder in WSL.

```bash
bash cmake/test-cross.sh dcmtk-port-d-1 "$DCMTK_BUILD_ROOT/upstream" \
    dcmtk-native/build/bin "$DCMTK_BUILD_ROOT/x86_64/bin" "$HOME/build/dcmtk-qnx/port-d/t3"
```

The script runs the standard suite with the same dictionaries and
conversion data on both sides. It compares the tests run, the pass counts
and the names of any failed tests. It saves the six suite logs in the last
folder. Shut down the guest with `qvm down dcmtk-port-d-1` when finished.
