# Network checks

Run these commands in Ubuntu from a checkout with the network patch
and the base patches from the main branch. The build stays on the Linux disk.

```bash
set -eo pipefail
root=$PWD
work=$HOME/build/dcmtk-qnx/port-c
vm=dcmtk-port-c-1
source "$HOME/qnx800/qnxsdp-env.sh"
mkdir -p "$work"
bash scripts/fetch-upstream.sh "$work/upstream"
cmake -S "$work/upstream" -B "$work/build" \
    -DCMAKE_TOOLCHAIN_FILE="$root/cmake/qnx.toolchain.cmake" \
    -C "$root/cmake/qnx-tryrun-answers.cmake" \
    -DQNX_ARCH=x86_64 -DCMAKE_BUILD_TYPE=Release \
    -DDCMTK_WITH_OPENSSL=ON -DDCMTK_WITH_ICONV=OFF -DDCMTK_WITH_STDLIBC_ICONV=OFF \
    -DDCMTK_MODULES='ofstd;oflog;oficonv;dcmdata;dcmnet;dcmtls;dcmqrdb;dcmwlm'
programs=(dcmnet_tests dcmtls_tests dcmqrdb_tests dcmwlm_tests
          echoscu storescu findscu movescu dcmqrscp)
cmake --build "$work/build" --parallel 6 --target "${programs[@]}"
qvm up "$vm" --mem 4G --cpus 8
trap 'qvm down "$vm"' EXIT
bin=$(qvm ssh "$vm" pwd)/network-bin
qvm ssh "$vm" mkdir -p "$bin"
files=()
for program in "${programs[@]}"; do files+=("$work/build/bin/$program"); done
qvm put "$vm" "${files[@]}" "$work/upstream/dcmdata/data/dicom.dic" "$bin"
qvm ssh "$vm" "cd '$bin' && chmod +x ${programs[*]}"
bash tests/target/dcmtk-network/check.sh t2 "$vm" "$bin" 2>&1 | tee "$work/t2-run.log"
bash tests/target/dcmtk-network/check.sh t4 "$vm" "$bin" 2>&1 | tee "$work/t4-run.log"
qvm down "$vm"
trap - EXIT
```

T2 runs every registered test in the four network modules. It checks
that the image sender was built with encryption support before running.

T4 starts the host demo for echo and worklist. It checks the returned
order `PHANTOM001` and the made up patient `TEST^PHANTOM`. The guest
archive stores the test image and answers find and move. A separate
encrypted archive starts on local ports `14242` and `18042`. The test
checks that an untrusted certificate leaves it empty. It trusts the test
certificate for the next send and verifies the stored order and instance
`2.25.265310147353300431179965549997381426014`.

Each run prints the folder with its logs. Use the host demo ports only
when they are free. The checker stops the services it starts.
