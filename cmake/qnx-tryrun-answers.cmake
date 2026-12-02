# Initial cache for DCMTK 3.7.1. Load with cmake -C.
set(DCMTK_NO_TRY_RUN TRUE CACHE BOOL "Use target probe answers")
# TODO: DCMTK_ICONV_FLAGS_ANALYZED from the native external iconv probe.
# TODO: DCMTK_FIXED_ICONV_CONVERSION_FLAGS from the same probe.
# TODO: DCMTK_STDLIBC_ICONV_HAS_DEFAULT_ENCODING from the libc iconv probe.
# The bundled oficonv needs none of these. Leave unmeasured answers undefined
# so upstream requests them when an external converter is selected.
