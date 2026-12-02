#include "../../product/outbox/outbox.h"
#include "../../product/scanstation/scanstation.h"
#include <type_traits>

using namespace dicom;
static_assert(std::is_abstract_v<Outbox>);
static_assert(std::is_abstract_v<ScanStation>);
static_assert(std::is_same_v<decltype(&Outbox::enqueue),
              Job (Outbox::*)(const Submission&)>);
static_assert(std::is_same_v<decltype(&Outbox::take_next),
              std::optional<Job> (Outbox::*)(Timestamp)>);
static_assert(std::is_same_v<decltype(&Outbox::recover), void (Outbox::*)()>);

int main() {
    Job job{};
    return job.state == State::queued && job.attempts == 0 ? 0 : 1;
}
