#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <iterator>
#include <string>
#include <unistd.h>

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) return 2;
    const std::string record{std::istreambuf_iterator<char>(input), {}};
    const int expected = std::stoi(argv[2]);
    const int fd = open("/dev/dicom/outbox", O_WRONLY);
    const auto result = fd == -1 ? -1 : write(fd, record.data(), record.size());
    const int error = result == -1 ? errno : 0;
    if (fd != -1) close(fd);
    if (error != expected || (error == 0 && result != static_cast<ssize_t>(record.size()))) {
        std::fprintf(stderr, "%s: received %zd bytes and error %d (%s), expected error %d\n",
                     argv[1], result, error, std::strerror(error), expected);
        return 1;
    }
    return 0;
}
