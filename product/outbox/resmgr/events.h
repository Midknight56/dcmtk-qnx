#pragma once

#include <devctl.h>
#include <sys/neutrino.h>

namespace dicom::device {

struct CompletionRequest {
    struct sigevent event;
    int number;
};

inline constexpr int register_completion = __DIOTF(_DCMD_MISC, 0x71, CompletionRequest);
inline constexpr int completion_code = _PULSE_CODE_MINAVAIL;

}
