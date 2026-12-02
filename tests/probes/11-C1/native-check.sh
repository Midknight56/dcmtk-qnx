#!/bin/sh
set -eu

cd "$HOME/check-11"

case ${1:-} in
    configure)
        CC=gcc CXX=g++ cmake -G 'Unix Makefiles' -S dcmtk -B native \
            -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF
        ;;
    build)
        cmake --build native --parallel 8 --target ofstd dcmdata
        sh ./check-libraries.sh native
        ;;
    *)
        printf 'usage: native-check.sh configure|build\n' >&2
        exit 2
        ;;
esac
