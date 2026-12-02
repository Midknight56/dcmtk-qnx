#pragma once
#include <cstdint>
#include <optional>
#include <string>

namespace dicom {
using Timestamp = std::int64_t; // Seconds since the Unix epoch, UTC.
enum class State { queued, sending, sent, failed };

struct Submission {
    std::string id;        // Stable SOP Instance UID supplied by the writer.
    std::string file_path; // Source object. The queue takes a private copy.
    std::string tag_text;  // UTF8 JSON object of confirmed DICOM tag values.
};

struct Job {
    std::string id;
    std::string file_path; // Owned object path.
    std::string tag_text;
    State state = State::queued;
    std::uint64_t attempts = 0;
    Timestamp created_at = 0;
    Timestamp retry_at = 0;
};

// Operations throw std::system_error on I/O errors. Transitions are durable
// on return. Multiple clients cannot claim the same job at the same time.
class Outbox {
public:
    virtual ~Outbox() = default;
    // Resource manager calls this after receiving one complete submission.
    // Repeating the same id and payload returns the existing job.
    virtual Job enqueue(const Submission& submission) = 0;
    // Claims the oldest eligible job and increments attempts before return.
    virtual std::optional<Job> take_next(Timestamp now) = 0;
    // Persist the archive reply first, then commit the state change.
    virtual void mark_sent(const std::string& id, const std::string& archive_reply) = 0;
    virtual void mark_failed(const std::string& id, Timestamp retry_at) = 0;
    // Apply durable replies first, then requeue any other sending jobs.
    virtual void recover() = 0;
};
}
