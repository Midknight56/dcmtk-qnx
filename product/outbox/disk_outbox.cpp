#include "disk_outbox.h"

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef __QNXNTO__
#include <sys/statvfs.h>
#endif

#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <limits>
#include <map>
#include <mutex>
#include <string_view>
#include <system_error>
#include <tuple>

namespace dicom {
namespace {
namespace fs = std::filesystem;

[[noreturn]] void fail(int code, const std::string& message, const fs::path& path) {
    throw std::system_error(code, std::generic_category(), message + ": " + path.string());
}

class File {
public:
    explicit File(int fd) : fd_(fd) {}
    ~File() { close(fd_); }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    int get() const { return fd_; }

private:
    int fd_;
};

File open_file(const fs::path& path, int flags) {
    const int fd = open(path.c_str(), flags | O_CLOEXEC, 0600);
    if (fd < 0) fail(errno, "open", path);
    return File(fd);
}

void sync_file(const File& file, const fs::path& path) {
    int result;
    do {
        result = fsync(file.get());
    } while (result == -1 && errno == EINTR);
    if (result == -1) fail(errno, "sync", path);
}

void make_directory(const fs::path& path) {
    if (mkdir(path.c_str(), 0700) == 0) return;
    const int code = errno;
    if (code != EEXIST || !fs::is_directory(path)) fail(code, "create directory", path);
}

// Record locks coordinate processes. This mutex also coordinates threads and handles
// multiple queue objects in the same process, where record locks share ownership.
std::mutex process_mutex;

class QueueLock {
public:
    explicit QueueLock(const fs::path& path)
        : thread_lock_(process_mutex), file_(open_file(path, O_RDWR | O_CREAT)) {
        struct flock lock{};
        lock.l_type = F_WRLCK;
        lock.l_whence = SEEK_SET;
        int result;
        do {
            result = fcntl(file_.get(), F_SETLKW, &lock);
        } while (result == -1 && errno == EINTR);
        if (result == -1) fail(errno, "lock queue", path);
    }

    void check_volume([[maybe_unused]] const fs::path& path) const {
#ifdef __QNXNTO__
        struct statvfs volume{};
        if (fstatvfs(file_.get(), &volume) == -1) fail(errno, "read queue volume", path);
        if (std::string_view(volume.f_basetype) != "qnx6") {
            fail(ENOTSUP, "queue needs a qnx6 volume", path);
        }
#endif
    }

    void sync_directory(const fs::path& path) const {
#ifdef __QNXNTO__
        // On qnx6, fsync on a regular file commits a snapshot of the volume.
        sync_file(file_, path);
#else
        sync_file(open_file(path, O_RDONLY | O_DIRECTORY), path);
#endif
    }

private:
    std::lock_guard<std::mutex> thread_lock_;
    File file_;
};

using Block = std::array<char, 16384>;

std::string_view read_block(const File& file, const fs::path& path, Block& block) {
    std::size_t size = 0;
    while (size < block.size()) {
        const auto n = read(file.get(), block.data() + size, block.size() - size);
        if (n == 0) break;
        if (n < 0) {
            if (errno == EINTR) continue;
            fail(errno, "read", path);
        }
        size += n;
    }
    return {block.data(), size};
}

void write_bytes(const File& file, const fs::path& path, std::string_view bytes) {
    while (!bytes.empty()) {
        const auto n = write(file.get(), bytes.data(), bytes.size());
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) fail(n == 0 ? EIO : errno, "write", path);
        bytes.remove_prefix(n);
    }
}

File open_object(const fs::path& path) {
    const int fd = open(path.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) fail(errno, "open object", path);
    struct stat info{};
    const int result = fstat(fd, &info);
    if (result == 0 && S_ISREG(info.st_mode)) return File(fd);
    const int code = result == 0 ? EINVAL : errno;
    close(fd);
    fail(code, "read regular object", path);
}

void copy_object(const fs::path& source, const fs::path& dest) {
    const auto input = open_object(source);
    const auto output = open_file(dest, O_WRONLY | O_CREAT | O_EXCL);
    Block buffer;
    for (auto bytes = read_block(input, source, buffer); !bytes.empty();
         bytes = read_block(input, source, buffer)) {
        write_bytes(output, dest, bytes);
    }
    sync_file(output, dest);
}

bool same_object(const fs::path& first, const fs::path& second) {
    const auto left = open_object(first);
    const auto right = open_object(second);
    Block left_buffer, right_buffer;
    for (;;) {
        const auto a = read_block(left, first, left_buffer);
        const auto b = read_block(right, second, right_buffer);
        if (a != b) return false;
        if (a.empty()) return true;
    }
}

std::string load(const fs::path& path) {
    const auto file = open_file(path, O_RDONLY);
    Block buffer;
    std::string data;
    for (auto bytes = read_block(file, path, buffer); !bytes.empty();
         bytes = read_block(file, path, buffer)) {
        data.append(bytes);
    }
    return data;
}

void replace_record(const QueueLock& guard, const fs::path& path, std::string_view data) {
    std::string temporary = (path.parent_path() / ".write.XXXXXX").string();
    const int fd = mkstemp(temporary.data());
    if (fd < 0) fail(errno, "create temporary record", path);
    const File file(fd);
    try {
        write_bytes(file, temporary, data);
        sync_file(file, temporary);
        fs::rename(temporary, path);
    } catch (...) {
        unlink(temporary.c_str());
        throw;
    }
    guard.sync_directory(path.parent_path());
}

std::string quote(std::string_view text) {
    constexpr std::string_view hex = "0123456789abcdef";
    std::string encoded = "\"";
    for (unsigned char byte : text) {
        if (byte == '"' || byte == '\\') {
            encoded += '\\';
            encoded += byte;
        } else if (byte < 0x20) {
            encoded += "\\u00";
            encoded += hex[byte >> 4];
            encoded += hex[byte & 15];
        } else {
            encoded += byte;
        }
    }
    return encoded + '"';
}

// The owned records use strings and decimal integers. Tag text remains opaque.
class Record {
public:
    Record(const fs::path& path, std::string_view data) : path_(path), data_(data) {
        expect('{');
        do {
            const auto field = read_string();
            expect(':');
            skip_space();
            const bool is_string = !data_.empty() && data_.front() == '"';
            auto value = is_string ? read_string() : read_number();
            if (!fields_.emplace(field, Field{std::move(value), is_string}).second) bad();
        } while (match(','));
        expect('}');
        skip_space();
        if (!data_.empty()) bad();
    }

    const std::string& string(const char* name) const { return field(name, true); }

    template<class Value>
    Value integer(const char* name) const {
        const auto& text = field(name, false);
        const auto end = text.data() + text.size();
        Value value;
        const auto parsed = std::from_chars(text.data(), end, value);
        if (parsed.ec != std::errc{} || parsed.ptr != end) bad();
        return value;
    }

    [[noreturn]] void bad() const { fail(EINVAL, "invalid outbox record", path_); }

private:
    struct Field {
        std::string text;
        bool is_string;
    };

    const std::string& field(const char* name, bool is_string) const {
        const auto it = fields_.find(name);
        if (it == fields_.end() || it->second.is_string != is_string) bad();
        return it->second.text;
    }

    void skip_space() {
        const auto start = data_.find_first_not_of(" \n\r\t");
        data_.remove_prefix(start == std::string_view::npos ? data_.size() : start);
    }

    bool match(char c) {
        skip_space();
        if (data_.empty() || data_.front() != c) return false;
        data_.remove_prefix(1);
        return true;
    }

    void expect(char c) {
        if (!match(c)) bad();
    }

    char next() {
        if (data_.empty()) bad();
        const char c = data_.front();
        data_.remove_prefix(1);
        return c;
    }

    char read_escape() {
        const char c = next();
        if (c == '"' || c == '\\') return c;
        if (c != 'u' || next() != '0' || next() != '0') bad();
        constexpr std::string_view hex = "0123456789abcdef";
        const auto high = hex.find(next());
        const auto low = hex.find(next());
        if (high >= 2 || low == std::string_view::npos) bad();
        return static_cast<char>(16 * high + low);
    }

    std::string read_string() {
        expect('"');
        std::string value;
        for (char c = next(); c != '"'; c = next()) {
            if (static_cast<unsigned char>(c) < 0x20) bad();
            value += c == '\\' ? read_escape() : c;
        }
        return value;
    }

    std::string read_number() {
        const auto start = data_;
        if (!data_.empty() && data_.front() == '-') data_.remove_prefix(1);
        const auto end = data_.find_first_not_of("0123456789");
        if (data_.empty() || end == 0) bad();
        data_.remove_prefix(end == std::string_view::npos ? data_.size() : end);
        return std::string(start.substr(0, start.size() - data_.size()));
    }

    fs::path path_;
    std::string_view data_;
    std::map<std::string, Field> fields_;
};

constexpr std::array<std::string_view, 4> state_names{"queued", "sending", "sent", "failed"};

std::string encode(const Job& job) {
    return "{\"id\":" + quote(job.id) + ",\"file_path\":\"object.dcm\",\"tag_text\":" + quote(job.tag_text) +
           ",\"state\":" + quote(state_names.at(static_cast<std::size_t>(job.state))) +
           ",\"attempts\":" + std::to_string(job.attempts) + ",\"created_at\":" +
           std::to_string(job.created_at) + ",\"retry_at\":" + std::to_string(job.retry_at) + "}\n";
}

Job load_job(const fs::path& directory) {
    const auto path = directory / "job.json";
    const auto data = load(path);
    const Record record(path, data);
    const auto& id = record.string("id");
    const auto state = std::find(state_names.begin(), state_names.end(), record.string("state"));
    if (id != directory.filename() || state == state_names.end() ||
        record.string("file_path") != "object.dcm") record.bad();
    return {id, (directory / "object.dcm").string(), record.string("tag_text"),
            static_cast<State>(state - state_names.begin()), record.integer<std::uint64_t>("attempts"),
            record.integer<Timestamp>("created_at"), record.integer<Timestamp>("retry_at")};
}

std::string load_reply(const fs::path& path) {
    const auto data = load(path);
    return Record(path, data).string("archive_reply");
}

bool valid_uid(std::string_view id) {
    return !id.empty() && id.size() <= 64 && id.front() != '.' && id.back() != '.' &&
           id.find("..") == std::string_view::npos &&
           id.find_first_not_of("0123456789.") == std::string_view::npos;
}

fs::path queue_path(const std::string& directory) {
    if (directory.empty()) fail(EINVAL, "missing queue directory", directory);
    auto path = fs::absolute(directory).lexically_normal();
    if (path != path.root_path() && !path.has_filename()) path = path.parent_path();
    return path;
}

class DiskOutbox final : public Outbox {
public:
    explicit DiskOutbox(const std::string& directory)
        : root_(queue_path(directory)), jobs_(root_ / "jobs"), lock_(root_ / ".lock") {
        make_directory(root_);
        const QueueLock guard(lock_);
        guard.check_volume(root_);
        make_directory(jobs_);
        guard.sync_directory(root_);
#ifndef __QNXNTO__
        guard.sync_directory(root_.parent_path());
#endif
    }

    Job enqueue(const Submission& submission) override {
        const auto directory = job_path(submission.id);
        const QueueLock guard(lock_);
        if (fs::exists(directory)) {
            const auto job = load_job(directory);
            if (job.tag_text != submission.tag_text || !same_object(job.file_path, submission.file_path)) {
                fail(EEXIST, "job id already has different content", directory);
            }
            guard.sync_directory(directory);
            guard.sync_directory(jobs_);
            return job;
        }

        const auto now = std::chrono::system_clock::now().time_since_epoch();
        Job job{submission.id, (directory / "object.dcm").string(), submission.tag_text,
                State::queued, 0, std::chrono::duration_cast<std::chrono::seconds>(now).count(), 0};
        std::string temporary = (jobs_ / ".enqueue.XXXXXX").string();
        if (!mkdtemp(temporary.data())) fail(errno, "create temporary job", directory);
        const fs::path staging = temporary;
        try {
            copy_object(submission.file_path, staging / "object.dcm");
            replace_record(guard, staging / "job.json", encode(job));
            fs::rename(staging, directory);
        } catch (...) {
            unlink((staging / "job.json").c_str());
            unlink((staging / "object.dcm").c_str());
            rmdir(staging.c_str());
            throw;
        }
        guard.sync_directory(jobs_);
        return job;
    }

    std::optional<Job> take_next(Timestamp now) override {
        const QueueLock guard(lock_);
        std::optional<Job> next;
        for (const auto& entry : fs::directory_iterator(jobs_)) {
            const auto& path = entry.path();
            if (!is_job(path) || fs::exists(path / "reply.json")) continue;
            auto job = load_job(path);
            const bool eligible = job.state == State::queued ||
                                  (job.state == State::failed && job.retry_at <= now);
            if (eligible && (!next || std::tie(job.created_at, job.id) < std::tie(next->created_at, next->id))) {
                next = std::move(job);
            }
        }
        if (next) {
            if (next->attempts == std::numeric_limits<std::uint64_t>::max()) {
                fail(EOVERFLOW, "job attempt count", job_path(next->id));
            }
            ++next->attempts;
            set_state(guard, *next, State::sending);
        }
        return next;
    }

    void mark_sent(const std::string& id, const std::string& archive_reply) override {
        const auto directory = job_path(id);
        const QueueLock guard(lock_);
        auto job = load_job(directory);
        const auto receipt = directory / "reply.json";
        if (fs::exists(receipt)) {
            if (load_reply(receipt) != archive_reply) fail(EEXIST, "different archive reply", receipt);
            guard.sync_directory(directory);
        } else {
            require_sending(job);
            replace_record(guard, receipt, "{\"archive_reply\":" + quote(archive_reply) + "}\n");
        }
        if (job.state != State::sent) set_state(guard, job, State::sent);
    }

    void mark_failed(const std::string& id, Timestamp retry_at) override {
        const auto directory = job_path(id);
        const QueueLock guard(lock_);
        auto job = load_job(directory);
        if (fs::exists(directory / "reply.json")) fail(EINVAL, "job has an archive reply", directory);
        if (job.state == State::failed && job.retry_at == retry_at) {
            guard.sync_directory(directory);
            return;
        }
        require_sending(job);
        set_state(guard, job, State::failed, retry_at);
    }

    void recover() override {
        const QueueLock guard(lock_);
        for (const auto& entry : fs::directory_iterator(jobs_)) {
            const auto& path = entry.path();
            if (!is_job(path)) continue;
            auto job = load_job(path);
            if (fs::exists(path / "reply.json")) {
                load_reply(path / "reply.json");
                if (job.state != State::sent) {
                    guard.sync_directory(path);
                    set_state(guard, job, State::sent);
                }
            } else if (job.state == State::sending) {
                set_state(guard, job, State::queued);
            } else if (job.state == State::sent) {
                fail(EINVAL, "sent job lacks an archive reply", path);
            }
        }
    }

private:
    fs::path job_path(const std::string& id) const {
        if (!valid_uid(id)) fail(EINVAL, "invalid instance id", id);
        return jobs_ / id;
    }

    bool is_job(const fs::path& path) const {
        const auto name = path.filename().string();
        if (name.rfind(".enqueue.", 0) == 0) return false;
        if (!valid_uid(name)) fail(EINVAL, "unexpected queue entry", path);
        return true;
    }

    void require_sending(const Job& job) const {
        if (job.state != State::sending) fail(EINVAL, "job is not sending", job_path(job.id));
    }

    void set_state(const QueueLock& guard, Job& job, State state, Timestamp retry_at = 0) const {
        job.state = state;
        job.retry_at = retry_at;
        replace_record(guard, job_path(job.id) / "job.json", encode(job));
    }

    fs::path root_;
    fs::path jobs_;
    fs::path lock_;
};
}

std::unique_ptr<Outbox> open_disk_outbox(const std::string& directory) {
    return std::make_unique<DiskOutbox>(directory);
}

}
