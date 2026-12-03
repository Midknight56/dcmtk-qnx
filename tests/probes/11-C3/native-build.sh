#!/bin/sh
set -eu
cd "$HOME/build/dcmtk-qnx/sol-e"
tar -xzf dcmtk-3.7.1.tar.gz
cmake -S dcmtk -B build \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_C_STANDARD_LIBRARIES=-lsocket -DCMAKE_CXX_STANDARD_LIBRARIES=-lsocket \
    -DDCMTK_DEFAULT_DICT=builtin -DDCMTK_WITH_TIFF=OFF \
    -DDCMTK_WITH_PNG=OFF -DDCMTK_WITH_XML=OFF -DDCMTK_WITH_ZLIB=OFF \
    -DDCMTK_WITH_OPENSSL=OFF -DDCMTK_WITH_ICONV=OFF -DDCMTK_WITH_WRAP=OFF \
    -DDCMTK_WITH_OPENJPEG=OFF -DDCMTK_WITH_DOXYGEN=OFF
cmake --build build --target "$@" --parallel 8
