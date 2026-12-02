#include "disk_outbox.h"

#include <arpa/inet.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cerrno>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <limits>
#include <map>
#include <stdexcept>
#include <system_error>

namespace {
using namespace dicom;
namespace fs = std::filesystem;
constexpr int count = 1000;
constexpr Timestamp retry_time = 4000000000;
const std::string tags = "{\"00081030\":\"Test \\\"image\\\"\",\"00100010\":\"Véra^Fixture\"}";

void require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

std::string id(int index) {
    return "2.25.1832277004615787123." + std::to_string(100000 + index);
}

Submission submission(int index) {
    return {id(index), "input/" + id(index) + ".dcm", tags};
}

std::string contents(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    require(file.is_open(), "open " + path.string());
    return {std::istreambuf_iterator<char>(file), {}};
}

template<class Operation>
void expect_error(int expected, Operation operation) {
    try {
        operation();
    } catch (const std::system_error& error) {
        require(error.code().value() == expected, error.what());
        return;
    }
    throw std::runtime_error("expected error " + std::to_string(expected));
}

Job claim(Outbox& queue, Timestamp now) {
    auto next = queue.take_next(now);
    require(next.has_value(), "expected an eligible job");
    require(next->state == State::sending && next->attempts > 0, "wrong claim state");
    return *next;
}

void focused() {
    auto queue = open_disk_outbox("focused");
    auto missing = submission(0);
    missing.file_path += ".missing";
    expect_error(ENOENT, [&] { queue->enqueue(missing); });
    require(!queue->take_next(0), "partial enqueue became visible");
    auto unsafe = submission(0);
    unsafe.id = "../outside";
    expect_error(EINVAL, [&] { queue->enqueue(unsafe); });

    queue->enqueue(submission(0));
    require(claim(*queue, 0).attempts == 1, "first claim count");
    queue->mark_failed(id(0), retry_time);
    require(!queue->take_next(retry_time - 1), "retried too early");
    require(claim(*queue, retry_time).attempts == 2, "retry count at deadline");
    queue->mark_sent(id(0), "OK " + id(0));
    queue->mark_sent(id(0), "OK " + id(0));
    require(!queue->take_next(retry_time), "sent job was claimable");

    auto job = queue->enqueue(submission(1));
    require(claim(*queue, 0).id == job.id, "receipt fixture claim");
    // Reproduce the filesystem state after a receipt sync and before the state change.
    const auto directory = fs::path("focused/jobs") / job.id;
    const auto reply = "{\"archive_reply\":\"OK " + job.id + "\"}";
    const int receipt = open((directory / "reply.json").c_str(), O_CREAT | O_EXCL | O_WRONLY, 0600);
    require(receipt >= 0, "open receipt fixture");
    require(write(receipt, reply.data(), reply.size()) == static_cast<ssize_t>(reply.size()) &&
            fsync(receipt) == 0 && close(receipt) == 0, "sync receipt fixture");
#ifndef __QNXNTO__
    const int parent = open(directory.c_str(), O_RDONLY);
    require(parent >= 0 && fsync(parent) == 0 && close(parent) == 0, "sync receipt directory");
#endif
    std::ofstream(directory / ".write.incomplete") << "partial update";
    fs::create_directory("focused/jobs/.enqueue.incomplete");
    queue->recover();
    queue->recover();
    job = queue->enqueue(submission(1));
    require(job.state == State::sent && job.attempts == 1 &&
            !queue->take_next(retry_time), "durable receipt lost to sending state");

    queue->enqueue(submission(2));
    int start[2];
    require(pipe(start) == 0, "create claimant start pipe");
    const pid_t child = fork();
    require(child >= 0, "fork second claimant");
    if (child == 0) {
        close(start[1]);
        char signal;
        try {
            if (read(start[0], &signal, 1) != 1) _exit(12);
            auto other = open_disk_outbox("focused");
            _exit(other->take_next(0) ? 10 : 11);
        } catch (...) {
            _exit(12);
        }
    }
    close(start[0]);
    require(write(start[1], "x", 1) == 1 && close(start[1]) == 0, "start second claimant");
    const auto own_claim = queue->take_next(0);
    int status = 0;
    require(waitpid(child, &status, 0) == child && WIFEXITED(status), "wait for second claimant");
    require(WEXITSTATUS(status) == (own_claim ? 11 : 10), "expected exactly one claimant");
    require(queue->enqueue(submission(2)).attempts == 1, "parallel claim increased attempts");
    std::cout << "Focused checks passed: partial enqueue, retry deadline, receipt recovery, parallel claim\n";
}

void seed(Outbox& queue) {
    for (int index = count - 1; index >= 0; --index) {
        const auto input = submission(index);
        const auto first = queue.enqueue(input);
        const auto repeat = queue.enqueue(input);
        require(first.state == State::queued && first.id == input.id &&
                first.file_path != input.file_path && repeat.file_path == first.file_path &&
                repeat.tag_text == tags && repeat.attempts == 0 &&
                repeat.created_at == first.created_at, "enqueue or repeat " + input.id);
    }
    auto conflict = submission(0);
    conflict.file_path = submission(1).file_path;
    expect_error(EEXIST, [&] { queue.enqueue(conflict); });
    conflict = submission(0);
    conflict.tag_text = "{}";
    expect_error(EEXIST, [&] { queue.enqueue(conflict); });
    std::cout << "Acknowledged 1000 distinct jobs and 1000 identical repeats. Rejected 2 conflicts.\n";
}

std::string store(const Job& job, const char* address, const char* port, int seconds) {
    const auto data = contents(job.file_path);
    const auto body = job.id + " " + std::to_string(data.size()) + "\n" + data;
    const int fd = socket(AF_INET, SOCK_STREAM, 0);
    require(fd >= 0, "open archive connection");
    const auto finish = [fd](std::string result) { close(fd); return result; };
    const timeval timeout{seconds, 0};
    require(setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) == 0 &&
            setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout) == 0,
            "set archive timeouts");
    sockaddr_in peer{};
    peer.sin_family = AF_INET;
    peer.sin_port = htons(static_cast<unsigned short>(std::stoi(port)));
    require(inet_pton(AF_INET, address, &peer.sin_addr) == 1, "parse archive address");
    if (connect(fd, reinterpret_cast<sockaddr*>(&peer), sizeof peer) != 0) return finish({});
    for (std::size_t offset = 0; offset < body.size();) {
        const auto n = send(fd, body.data() + offset, body.size() - offset, 0);
        if (n <= 0) return finish({});
        offset += n;
    }
    std::string reply;
    for (char byte; reply.size() < 128 && recv(fd, &byte, 1, 0) == 1; reply += byte) {
        if (byte == '\n') return finish(reply);
    }
    return finish({});
}

void drain(Outbox& queue, const char* address, const char* port) {
    int sent = 0;
    while (auto job = queue.take_next(retry_time)) {
        const auto reply = store(*job, address, port, 10);
        require(reply == "OK " + job->id, "archive reply for " + job->id);
        queue.mark_sent(job->id, reply);
        if (++sent % 100 == 0) std::cout << "Recorded " << sent << " receipts\n" << std::flush;
    }
    require(sent == count, "wrong number of jobs drained");
}

void verify(Outbox& queue, int argc, char** argv) {
    std::map<std::string, int> extra_attempts;
    for (int i = 2; i < argc; ++i) ++extra_attempts[argv[i]];
    queue.recover();
    std::uint64_t attempts = 0;
    for (int index = 0; index < count; ++index) {
        const auto input = submission(index);
        const auto job = queue.enqueue(input);
        require(job.id == input.id && job.state == State::sent && job.tag_text == tags &&
                job.attempts == 1u + extra_attempts[job.id] &&
                contents(job.file_path) == contents(input.file_path), "recovered job " + input.id);
        attempts += job.attempts;
    }
    require(attempts == count + static_cast<unsigned>(argc - 2), "wrong attempt total");
    require(!queue.take_next(std::numeric_limits<Timestamp>::max()), "queue was still claimable");
    std::cout << "Verified 1000 accepted jobs, 1000 receipts, " << attempts
              << " send attempts and 1000 matching private copies after restart\n";
}
}

int main(int argc, char** argv) {
    try {
        std::signal(SIGPIPE, SIG_IGN);
        require(argc >= 2, "missing test action");
        const std::string action = argv[1];
        if (action == "focused") {
            focused();
            return 0;
        }
        auto queue = open_disk_outbox("queue");
        if (action == "seed") seed(*queue);
        else if (action == "recover") queue->recover();
        else if (action == "pending") {
            require(argc == 3, "missing interrupted id");
            const std::string uid = argv[2];
            const auto job = queue->enqueue({uid, "input/" + uid + ".dcm", tags});
            require(job.state == State::sending &&
                    !fs::exists(fs::path(job.file_path).parent_path() / "reply.json"),
                    "interrupted job was not sending without a receipt: " + uid);
            std::cout << "Reopened sending job without a local receipt: " << uid << '\n';
        }
        else if (action == "claim") {
            const auto job = claim(*queue, 0);
            std::cout << "Claim persisted before transfer: " << job.id << std::endl;
            for (;;) pause();
        } else if (action == "drop" || action == "hold") {
            require(argc == 4, "missing archive address");
            const auto job = claim(*queue, 0);
            const auto reply = store(job, argv[2], argv[3], action == "drop" ? 3 : 60);
            require(action == "drop" && reply.empty(), "unexpected return at interruption: " + reply);
            queue->mark_failed(job.id, retry_time);
            const auto failed = queue->enqueue({job.id, job.file_path, job.tag_text});
            require(failed.state == State::failed && failed.retry_at == retry_time,
                    "network failure was not saved");
            std::cout << "Network cut saved failed job: " << job.id << std::endl;
        } else if (action == "drain") {
            require(argc == 4, "missing archive address");
            drain(*queue, argv[2], argv[3]);
        } else if (action == "verify") verify(*queue, argc, argv);
        else throw std::runtime_error("unknown test action");
    } catch (const std::exception& error) {
        std::cerr << "T5 FAIL: " << error.what() << '\n';
        return 1;
    }
}
