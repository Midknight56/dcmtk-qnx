# Read from the upstream docs/CMake files. INSTALL says to mark the flags analyzed.
set(DCMTK_ICONV_FLAGS_ANALYZED TRUE CACHE BOOL "Skip the iconv flags run")

# Read from the upstream docs/CMake files. INSTALL gives this default for iconv.cc.
# Guess for QNX 8.0 x86_64 when using a system iconv.
set(DCMTK_FIXED_ICONV_CONVERSION_FLAGS "AbortTranscodingOnIllegalSequence"
    CACHE STRING "Default behavior for an invalid byte sequence")

# Read from the upstream docs/CMake files. INSTALL gives FALSE as the lciconv.cc default.
# Guess for QNX 8.0 x86_64 when using a system iconv.
set(DCMTK_STDLIBC_ICONV_HAS_DEFAULT_ENCODING FALSE
    CACHE BOOL "Whether iconv_open accepts an empty encoding")
