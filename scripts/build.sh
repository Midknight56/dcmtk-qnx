#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=${DCMTK_BUILD_ROOT:-"$PWD/build"}
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
mkdir -p "$work"
make -C tests/host test CXX="${HOST_CXX:-g++}" OUT="$work/host"
for cpu in gcc_ntox86_64 gcc_ntoaarch64le; do
    q++ "-V$cpu" -std=c++17 -Wall -Wextra -Werror tests/host/contracts.cpp -o "$work/contracts-$cpu"
done
echo "Built product contracts for x86_64 and aarch64"
exec bash scripts/build-native.sh "$@"
