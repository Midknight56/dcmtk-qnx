#!/usr/bin/env bash
set -euo pipefail

port=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$port/../../.." && pwd -P)
work=$(mktemp -d "${TMPDIR:-/tmp}/dcmtk-standalone.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

cp -a -- "$port" "$work/port"
make -C "$work/port" CPULIST=x86_64 WORK_ROOT="$work/work" all

diff -ru -- "$repo/patches" "$work/port/patches"
cmp -- "$repo/cmake/qnx-tryrun-answers.cmake" "$work/port/cmake/qnx-tryrun-answers.cmake"
printf 'Standalone PASS: x86_64 build and shared file checks\n'
