#pragma once

#include "../outbox.h"

#include <cstddef>
#include <filesystem>
#include <string_view>

namespace dicom::device {

inline constexpr std::size_t max_record_size = 64 * 1024;

Submission parse_submission(std::string_view record);
std::string read_status(const std::filesystem::path& queue);

}
