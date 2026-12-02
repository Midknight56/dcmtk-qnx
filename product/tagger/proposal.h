#pragma once

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <string>
#include <string_view>

#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

namespace dicom::tagger {
namespace detail {
constexpr std::size_t max_picture = 16 * 1024 * 1024;
constexpr std::array<std::string_view, 5> body_parts{"ABDOMEN", "CHEST", "HEAD", "NECK", "PELVIS"};
using Clock = std::chrono::steady_clock;

class LocalConnection {
public:
    LocalConnection() : fd_(socket(AF_INET, SOCK_STREAM, 0)) {}
    ~LocalConnection() { if (fd_ >= 0) close(fd_); }
    LocalConnection(const LocalConnection&) = delete;
    LocalConnection& operator=(const LocalConnection&) = delete;

    bool open(unsigned short port) const {
        if (fd_ < 0 || fcntl(fd_, F_SETFL, O_NONBLOCK) == -1) return false;
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_port = htons(port);
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (connect(fd_, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) == 0) return true;
        if (errno != EINPROGRESS || !ready(POLLOUT)) return false;
        int error = 0;
        socklen_t length = sizeof(error);
        return getsockopt(fd_, SOL_SOCKET, SO_ERROR, &error, &length) == 0 && error == 0;
    }

    bool write(const void* buffer, std::size_t size) const {
        const auto* data = static_cast<const char*>(buffer);
        while (size && ready(POLLOUT)) {
            const auto count = send(fd_, data, size, MSG_NOSIGNAL);
            if (count < 0 && retry()) continue;
            if (count <= 0) return false;
            data += count;
            size -= static_cast<std::size_t>(count);
        }
        return size == 0;
    }

    std::string read_term() const {
        std::array<char, 18> reply{};
        std::size_t used = 0;
        while (used < reply.size() && ready(POLLIN)) {
            const auto count = recv(fd_, reply.data() + used, reply.size() - used, 0);
            if (count < 0 && retry()) continue;
            if (count < 0) break;
            if (count == 0) {
                if (used == 0 || reply[used - 1] != '\n') break;
                const std::string_view term(reply.data(), used - 1);
                if (std::find(body_parts.begin(), body_parts.end(), term) != body_parts.end()) {
                    return std::string(term);
                }
                break;
            }
            used += static_cast<std::size_t>(count);
        }
        return {};
    }

private:
    static bool retry() { return errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK; }

    bool ready(short events) const {
        pollfd descriptor{fd_, events, 0};
        for (;;) {
            const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline_ - Clock::now());
            if (left.count() <= 0) return false;
            const int result = poll(&descriptor, 1, static_cast<int>(left.count()));
            if (result < 0 && errno == EINTR) continue;
            return result > 0;
        }
    }

    const int fd_;
    const Clock::time_point deadline_ = Clock::now() + std::chrono::seconds(3);
};
}

inline std::string propose(const std::string& path, unsigned short port) {
    if (!port) return {};
    std::ifstream picture(path, std::ios::binary | std::ios::ate);
    const auto size = static_cast<std::streamoff>(picture.tellg());
    if (size < 2 || size > static_cast<std::streamoff>(detail::max_picture)) return {};
    std::string bytes(static_cast<std::size_t>(size), '\0');
    if (!picture.seekg(0).read(bytes.data(), size) || bytes.compare(0, 2, "BM") != 0) return {};

    detail::LocalConnection local;
    const auto length = htonl(static_cast<std::uint32_t>(size));
    if (!local.open(port) || !local.write(&length, sizeof(length)) || !local.write(bytes.data(), bytes.size())) {
        return {};
    }
    return local.read_term();
}
}
