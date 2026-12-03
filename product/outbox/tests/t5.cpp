#include <fcntl.h>
#include <unistd.h>

#include <charconv>
#include <cerrno>
#include <cstdio>
#include <fstream>
#include <string>
#include <string_view>

namespace {

constexpr char device[] = "/dev/dicom/outbox";

bool number(std::string_view value, unsigned& result) {
    const auto end = value.data() + value.size();
    const auto parsed = std::from_chars(value.data(), end, result);
    return parsed.ec == std::errc{} && parsed.ptr == end;
}

int submit(std::ifstream& jobs, unsigned first, unsigned count) {
    std::string record;
    for (unsigned i = 0; i < first; ++i) {
        if (!std::getline(jobs, record)) {
            std::fprintf(stderr, "Missing job %u\n", i);
            return 1;
        }
    }
    const int fd = open(device, O_WRONLY);
    if (fd == -1) {
        std::perror(device);
        return 1;
    }
    for (unsigned i = 0; i < count; ++i) {
        if (!std::getline(jobs, record)) {
            std::fprintf(stderr, "Missing job %u\n", first + i);
            close(fd);
            return 1;
        }
        record.push_back('\n');
        ssize_t written;
        do {
            written = write(fd, record.data(), record.size());
        } while (written == -1 && errno == EINTR);
        if (written != static_cast<ssize_t>(record.size())) {
            if (written < 0) std::perror(device);
            std::fprintf(stderr, "Job %u did not receive a full write receipt\n", first + i);
            close(fd);
            return 1;
        }
    }
    if (close(fd) == -1) {
        std::perror(device);
        return 1;
    }
    return 0;
}

}

int main(int argc, char** argv) {
    unsigned first;
    unsigned count;
    if (argc != 4 || !number(argv[2], first) || !number(argv[3], count) || count == 0) {
        std::fprintf(stderr, "Usage: submit MANIFEST FIRST COUNT\n");
        return 1;
    }
    std::ifstream jobs(argv[1]);
    if (!jobs) {
        std::fprintf(stderr, "Cannot read job manifest\n");
        return 1;
    }
    return submit(jobs, first, count);
}
