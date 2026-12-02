#pragma once

#include "outbox.h"

#include <memory>

namespace dicom {

// The directory and all its files belong to the service. The parent must exist.
// The service calls recover once at startup, before starting any senders.
std::unique_ptr<Outbox> open_disk_outbox(const std::string& directory);

}
