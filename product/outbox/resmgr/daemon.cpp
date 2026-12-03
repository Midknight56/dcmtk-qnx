#include "dcmtk/config/osconfig.h"
#include "dcmtk/dcmdata/dcdeftag.h"
#include "dcmtk/dcmdata/dcfilefo.h"
#include "dcmtk/dcmdata/dcitem.h"

#include "../disk_outbox.h"
#include "completions.h"
#include "events.h"
#include "protocol.h"

#include <fcntl.h>
#include <grp.h>
#include <pthread.h>
#include <pwd.h>
#include <spawn.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/procmgr.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <new>
#include <stdexcept>
#include <system_error>
#include <thread>
#include <vector>

extern char** environ;

namespace {

namespace fs = std::filesystem;
using namespace std::chrono_literals;

constexpr char device_path[] = "/dev/dicom/outbox";
constexpr char capture_user[] = "qnxuser";

struct Config {
    fs::path queue;
    std::string storescu;
    std::vector<std::string> tls;
    std::string host;
    std::string port;
    std::string archive;
    bool queue_only = false;
};

bool absolute(std::string_view value) {
    return !value.empty() && value.front() == '/';
}

Config parse_args(int argc, char** argv) {
    const auto usage = [] {
        throw std::invalid_argument(
            "Usage: dicom-outboxd --queue PATH --storescu PATH "
            "(--plain | --tls CA CERT KEY) HOST PORT ARCHIVE_AE [--queue-only]");
    };
    if (argc < 9 || std::string_view(argv[1]) != "--queue" || !absolute(argv[2]) ||
        std::string_view(argv[3]) != "--storescu" || !absolute(argv[4])) usage();
    Config config;
    config.queue = fs::path(argv[2]).lexically_normal();
    config.storescu = argv[4];
    int pos = 6;
    const std::string_view mode(argv[5]);
    if (mode == "--tls") {
        if (argc < 12 || !absolute(argv[6]) || !absolute(argv[7]) || !absolute(argv[8])) usage();
        config.tls = {"+tls", argv[8], argv[7], "-pw", "+cf", argv[6], "-rc"};
        pos = 9;
    } else if (mode != "--plain") {
        usage();
    }
    config.host = argv[pos++];
    config.port = argv[pos++];
    config.archive = argv[pos++];
    if (argc == pos + 1 && std::string_view(argv[pos]) == "--queue-only") {
        ++pos;
        config.queue_only = true;
    }
    unsigned port = 0;
    const auto end = config.port.data() + config.port.size();
    const auto parsed = std::from_chars(config.port.data(), end, port);
    if (argc != pos || config.queue == config.queue.root_path() ||
        config.host.empty() || config.host.front() == '-' ||
        config.host.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.:-%_") != std::string::npos ||
        port == 0 || port > 65535 || parsed.ec != std::errc{} || parsed.ptr != end ||
        config.archive.empty() || config.archive.size() > 16 ||
        config.archive.front() == '+' || config.archive.front() == '-' ||
        std::any_of(config.archive.begin(), config.archive.end(),
                    [](unsigned char c) { return c < ' ' || c > '~' || c == '\\'; })) usage();
    return config;
}

[[noreturn]] void fail(int code, const char* action) {
    throw std::system_error(code, std::generic_category(), action);
}

class File {
public:
    File(int fd, const char* action) : fd_(fd) {
        if (fd_ == -1) fail(errno, action);
    }
    ~File() { close(fd_); }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    int get() const { return fd_; }

private:
    int fd_;
};

class StagedObject {
public:
    explicit StagedObject(const fs::path& queue) : path_(queue / ".incoming") {}
    ~StagedObject() { unlink(path_.c_str()); }

    std::string copy(const std::string& source, const std::string& id) {
        const File input(open(source.c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK), "open submitted object");
        struct stat info{};
        if (fstat(input.get(), &info) == -1) fail(errno, "inspect submitted object");
        if (!S_ISREG(info.st_mode)) fail(EINVAL, "submitted object must be a regular file");
        const File output(open(path_.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600), "stage object");
        std::array<char, 16384> buffer;
        for (;;) {
            const auto count = read(input.get(), buffer.data(), buffer.size());
            if (count == -1 && errno == EINTR) continue;
            if (count == -1) fail(errno, "read submitted object");
            if (count == 0) break;
            std::string_view remaining(buffer.data(), count);
            while (!remaining.empty()) {
                const auto n = write(output.get(), remaining.data(), remaining.size());
                if (n == -1 && errno == EINTR) continue;
                if (n <= 0) fail(n == -1 ? errno : EIO, "stage submitted object");
                remaining.remove_prefix(n);
            }
        }

        DcmFileFormat file;
        OFString uid;
        if (file.loadFile(path_.c_str()).bad() ||
            file.getDataset()->findAndGetOFStringArray(DCM_SOPInstanceUID, uid).bad() ||
            std::string_view(uid.c_str(), uid.size()) != id) {
            fail(EINVAL, "submitted object id does not match record");
        }
        return path_.string();
    }

private:
    fs::path path_;
};

dicom::Timestamp now() {
    const auto since_epoch = std::chrono::system_clock::now().time_since_epoch();
    return std::chrono::duration_cast<std::chrono::seconds>(since_epoch).count();
}

bool store(const Config& config, const dicom::Job& job) {
    std::vector<std::string> args{config.storescu, "-ll", "error", "-R", "-to", "5", "-ts", "15", "-ta", "10",
                                  "-td", "15", "-aet", "SCANSTATION", "-aec", config.archive};
    args.insert(args.end(), config.tls.begin(), config.tls.end());
    args.insert(args.end(), {config.host, config.port, job.file_path});
    std::vector<char*> command;
    for (auto& arg : args) command.push_back(arg.data());
    command.push_back(nullptr);
    pid_t child;
    const int error = posix_spawn(&child, config.storescu.c_str(), nullptr, nullptr, command.data(), environ);
    if (error != 0) {
        std::fprintf(stderr, "Could not start the archive sender, error %d\n", error);
        return false;
    }
    int status;
    pid_t result;
    do {
        result = waitpid(child, &status, 0);
    } while (result == -1 && errno == EINTR);
    return result == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

struct CompletionEndpoint {
    rcvid_t receive_id;
    struct sigevent event;
};

class Service {
public:
    explicit Service(Config config)
        : config_(std::move(config)), queue_(dicom::open_disk_outbox(config_.queue.string())),
          lease_(open((config_.queue / ".daemon").c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0600), "open daemon lock") {
        struct flock lock{};
        lock.l_type = F_WRLCK;
        lock.l_whence = SEEK_SET;
        if (fcntl(lease_.get(), F_SETLK, &lock) == -1) fail(errno, "claim outbox daemon lock");
        const auto staging = config_.queue / ".incoming";
        if (unlink(staging.c_str()) == -1 && errno != ENOENT) fail(errno, "clean staging file");
        queue_->recover();
    }

    void enqueue(std::string_view record, int number) {
        auto submission = dicom::device::parse_submission(record);
        StagedObject stage(config_.queue);
        submission.file_path = stage.copy(submission.file_path, submission.id);
        const std::lock_guard<std::mutex> lock(mutex_);
        const bool bound = number != 0 && completions_.bind(number, submission.id);
        try {
            if (queue_->enqueue(submission).state == dicom::State::sent) {
                notify(submission.id, true);
            }
        } catch (...) {
            if (bound) completions_.rollback(number);
            throw;
        }
    }

    int subscribe(CompletionEndpoint endpoint) {
        const std::lock_guard<std::mutex> lock(mutex_);
        const int number = completions_.subscribe(endpoint);
        log_subscriptions();
        return number;
    }

    void unsubscribe(int number) {
        const std::lock_guard<std::mutex> lock(mutex_);
        if (completions_.remove(number)) log_subscriptions();
    }

    std::string status() {
        const std::lock_guard<std::mutex> lock(mutex_);
        std::fputs("Outbox status snapshot\n", stderr);
        return dicom::device::read_status(config_.queue);
    }

    void send() {
        if (config_.queue_only) return;
        std::thread([this] {
            try {
                int policy;
                sched_param params{};
                int error = pthread_getschedparam(pthread_self(), &policy, &params);
                if (error != 0) fail(error, "read sender priority");
                const int minimum = sched_get_priority_min(policy);
                if (minimum < 0) fail(errno, "read minimum sender priority");
                if (params.sched_priority > minimum) {
                    --params.sched_priority;
                    error = pthread_setschedparam(pthread_self(), policy, &params);
                    if (error != 0) fail(error, "lower sender priority");
                }
                for (;;) {
                    std::optional<dicom::Job> job;
                    {
                        const std::lock_guard<std::mutex> lock(mutex_);
                        job = queue_->take_next(now());
                    }
                    if (!job) {
                        std::this_thread::sleep_for(1s);
                        continue;
                    }
                    const bool accepted = store(config_, *job);
                    const std::lock_guard<std::mutex> lock(mutex_);
                    if (accepted) queue_->mark_sent(job->id, "C-STORE accepted by " + config_.archive);
                    else queue_->mark_failed(job->id, now() + 10);
                    notify(job->id, accepted);
                }
            } catch (const std::exception& error) {
                std::fprintf(stderr, "Outbox sender stopped, %s\n", error.what());
                std::_Exit(EXIT_FAILURE);
            }
        }).detach();
    }

private:
    void log_subscriptions() const {
        std::fprintf(stderr, "Completion registrations %zu\n", completions_.size());
    }

    void notify(std::string_view id, bool sent) {
        const auto count = completions_.size();
        completions_.complete(id, sent, [](CompletionEndpoint endpoint, int value) {
            endpoint.event.sigev_value.sival_int = value;
            if (MsgDeliverEvent(endpoint.receive_id, &endpoint.event) == 0) return true;
            std::fprintf(stderr, "Could not deliver completion event, error %d\n", errno);
            return false;
        });
        if (completions_.size() != count) log_subscriptions();
    }

    Config config_;
    std::unique_ptr<dicom::Outbox> queue_;
    File lease_;
    std::mutex mutex_;
    dicom::device::CompletionJobs<CompletionEndpoint> completions_;
};

struct OpenFile : iofunc_ocb_t {
    std::optional<std::string> status;
    int completion_number = 0;
};

Service* service;
gid_t capture_gid;

iofunc_ocb_t* allocate_open(resmgr_context_t*, iofunc_attr_t*) {
    return new (std::nothrow) OpenFile{};
}

void free_open(iofunc_ocb_t* file) {
    auto* open = static_cast<OpenFile*>(file);
    if (open->completion_number != 0) service->unsubscribe(open->completion_number);
    delete open;
}

int check_writer(resmgr_context_t* context, int flags) {
    struct _client_info* client = nullptr;
    const int status = iofunc_client_info_ext(context, flags & O_REALIDS, &client, _NTO_CLIENTINFO_GETGROUPS);
    if (status != EOK) return status;
    const auto& cred = client->cred;
    const auto* groups = cred.grouplist;
    const auto* end = groups + cred.ngroups;
    const bool allowed = cred.egid == capture_gid || std::find(groups, end, capture_gid) != end;
    iofunc_client_info_ext_free(&client);
    return allowed ? EOK : EACCES;
}

int open_device(resmgr_context_t* context, io_open_t* message, iofunc_attr_t* attr, void* extra) {
    if (message->connect.ioflag & _IO_FLAG_WR) {
        const int status = check_writer(context, message->connect.ioflag);
        if (status != EOK) return status;
    }
    return iofunc_open_default(context, message, attr, extra);
}

int read_device(resmgr_context_t* context, io_read_t* message, iofunc_ocb_t* control) {
    const int status = iofunc_read_verify(context, message, control, nullptr);
    if (status != EOK) return status;
    if ((message->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;
    auto& file = *static_cast<OpenFile*>(control);
    const auto requested = _IO_READ_GET_NBYTES(message);
    if (requested == 0) {
        _IO_SET_READ_NBYTES(context, 0);
        return _RESMGR_NPARTS(0);
    }
    try {
        if (!file.status) file.status = service->status();
    } catch (const std::bad_alloc&) {
        return ENOMEM;
    } catch (const std::exception&) {
        return EIO;
    }
    const auto offset = static_cast<std::size_t>(file.offset);
    const auto size = offset >= file.status->size() ? 0 :
        std::min<std::size_t>(requested, file.status->size() - offset);
    _IO_SET_READ_NBYTES(context, size);
    if (size == 0) return _RESMGR_NPARTS(0);
    SETIOV(context->iov, file.status->data() + offset, size);
    file.offset += size;
    return _RESMGR_NPARTS(1);
}

int write_device(resmgr_context_t* context, io_write_t* message, iofunc_ocb_t* control) {
    const int status = iofunc_write_verify(context, message, control, nullptr);
    if (status != EOK) return status;
    if ((message->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;
    const int writer = check_writer(context, control->ioflag);
    if (writer != EOK) return writer;
    const auto size = _IO_WRITE_GET_NBYTES(message);
    if (size == 0) return EINVAL;
    if (size > dicom::device::max_record_size) return EMSGSIZE;
    try {
        std::string record(size, '\0');
        const auto copied = resmgr_msgget(context, record.data(), record.size(), sizeof(message->i));
        if (copied == -1) return errno;
        if (static_cast<std::size_t>(copied) != record.size()) return EINVAL;
        service->enqueue(record, static_cast<OpenFile*>(control)->completion_number);
    } catch (const std::system_error& error) {
        return error.code().value();
    } catch (const std::bad_alloc&) {
        return ENOMEM;
    } catch (const std::exception&) {
        return EIO;
    }
    _IO_SET_WRITE_NBYTES(context, size);
    return _RESMGR_NPARTS(0);
}

int control_device(resmgr_context_t* context, io_devctl_t* message, iofunc_ocb_t* control) {
    if (message->i.dcmd != dicom::device::register_completion) {
        return iofunc_devctl_default(context, message, control);
    }
    if (!(control->ioflag & _IO_FLAG_WR)) return EBADF;
    const int writer = check_writer(context, control->ioflag);
    if (writer != EOK) return writer;
    auto& file = *static_cast<OpenFile*>(control);
    if (file.completion_number != 0) return EALREADY;

    dicom::device::CompletionRequest request{};
    if (message->i.nbytes != sizeof(request)) return EINVAL;
    const auto size = resmgr_msgget(context, &request, sizeof(request), sizeof(message->i));
    if (size == -1) return errno;
    if (static_cast<std::size_t>(size) != sizeof(request) || request.number != 0) return EINVAL;
    constexpr int flags = SIGEV_FLAG_HANDLE | SIGEV_FLAG_UPDATEABLE;
    if ((request.event.sigev_notify & flags) != flags || SIGEV_GET_TYPE(&request.event) != SIGEV_PULSE) {
        return EINVAL;
    }
    if (MsgVerifyEvent(context->rcvid, &request.event) == -1) return errno;

    try {
        request.number = service->subscribe({context->rcvid, request.event});
    } catch (const std::system_error& error) {
        return error.code().value();
    } catch (const std::bad_alloc&) {
        return ENOMEM;
    }
    file.completion_number = request.number;
    message->o = {};
    message->o.nbytes = sizeof(request);
    std::memcpy(_DEVCTL_DATA(message->o), &request, sizeof(request));
    return _RESMGR_PTR(context, &message->o, sizeof(message->o) + sizeof(request));
}

int seek_device(resmgr_context_t*, io_lseek_t*, iofunc_ocb_t*) {
    return ESPIPE;
}

void drop_privileges(uid_t uid, gid_t gid) {
    if (geteuid() != uid) {
        if (geteuid() != 0) fail(EPERM, "start outbox as the capture user or administrator");
        if (setgroups(0, nullptr) == -1 || setgid(gid) == -1 || setuid(uid) == -1) {
            fail(errno, "switch to capture user");
        }
    }
    constexpr unsigned keep = PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK;
    constexpr unsigned deny = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;
    const int error = procmgr_ability(0, keep | PROCMGR_AID_SPAWN, keep | PROCMGR_AID_PROT_EXEC,
                                     deny | PROCMGR_AID_EOL);
    if (error != EOK) fail(error, "limit outbox abilities");
}

void serve(Config config) {
    const passwd* account = getpwnam(capture_user);
    if (!account || account->pw_uid == 0) fail(EINVAL, "missing capture user qnxuser");
    const uid_t capture_uid = account->pw_uid;
    capture_gid = account->pw_gid;
    if (capture_gid == 0) fail(EINVAL, "capture user needs a separate group");
    umask(0077);

    dispatch_t* dispatch = dispatch_create();
    if (!dispatch) fail(errno, "create outbox dispatch");
    resmgr_attr_t limits{};
    limits.nparts_max = 1;
    limits.msg_max_size = 2048;
    iofunc_funcs_t callbacks{_IOFUNC_NFUNCS, allocate_open, free_open, nullptr, nullptr, nullptr};
    iofunc_mount_t mount{};
    mount.funcs = &callbacks;
    iofunc_attr_t attr;
    iofunc_attr_init(&attr, S_IFCHR | 0664, nullptr, nullptr);
    attr.uid = 0;
    attr.gid = capture_gid;
    attr.mount = &mount;
    resmgr_connect_funcs_t connects;
    resmgr_io_funcs_t operations;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connects, _RESMGR_IO_NFUNCS, &operations);
    connects.open = open_device;
    operations.read = read_device;
    operations.write = write_device;
    operations.devctl = control_device;
    operations.lseek = seek_device;
    if (resmgr_attach(dispatch, &limits, device_path, _FTYPE_ANY, 0, &connects, &operations, &attr) == -1) {
        fail(errno, "register outbox device");
    }
    drop_privileges(capture_uid, capture_gid);
    if (access(config.storescu.c_str(), X_OK) == -1) fail(errno, "access archive sender");
    Service outbox(std::move(config));
    service = &outbox;
    dispatch_context_t* context = dispatch_context_alloc(dispatch);
    if (!context) fail(errno, "allocate outbox dispatch context");
    outbox.send();
    std::printf("Outbox ready, pid %ld\n", static_cast<long>(getpid()));
    std::fflush(stdout);
    for (;;) {
        dispatch_context_t* next = dispatch_block(context);
        if (next) dispatch_handler(next);
        else if (errno != EINTR) {
            std::fprintf(stderr, "Outbox dispatch stopped, error %d\n", errno);
            std::_Exit(EXIT_FAILURE);
        }
    }
}

}

int main(int argc, char** argv) {
    try {
        serve(parse_args(argc, argv));
    } catch (const std::exception& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return EXIT_FAILURE;
    }
}
