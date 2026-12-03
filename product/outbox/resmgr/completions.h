#pragma once

#include <cerrno>
#include <climits>
#include <map>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>

namespace dicom::device {

template<class Endpoint>
class CompletionJobs {
public:
    int subscribe(Endpoint endpoint) {
        if (watches_.size() == 256) fail(EAGAIN, "outbox completion limit reached");
        if (last_number_ == INT_MAX) fail(EOVERFLOW, "outbox completion numbers exhausted");
        const int number = last_number_ + 1;
        watches_.emplace(number, Watch{std::move(endpoint), {}, false});
        last_number_ = number;
        return number;
    }

    bool bind(int number, std::string_view id) {
        const auto watch = watches_.find(number);
        if (watch == watches_.end()) fail(ENOTCONN, "outbox completion subscription ended");
        auto& job = watch->second.id;
        if (job == id) return false;
        if (!job.empty()) fail(EBUSY, "outbox handle already tracks another job");
        job = id;
        return true;
    }

    void rollback(int number) { watches_.at(number).id.clear(); }
    bool remove(int number) { return watches_.erase(number) != 0; }
    std::size_t size() const { return watches_.size(); }

    template<class Deliver>
    void complete(std::string_view id, bool sent, Deliver deliver) {
        for (auto entry = watches_.begin(); entry != watches_.end();) {
            auto current = entry++;
            auto& [number, watch] = *current;
            if (watch.done || watch.id != id) continue;
            if (deliver(watch.endpoint, sent ? number : -number)) watch.done = sent;
            else watches_.erase(current);
        }
    }

private:
    struct Watch {
        Endpoint endpoint;
        std::string id;
        bool done;
    };

    [[noreturn]] static void fail(int error, const char* message) {
        throw std::system_error(error, std::generic_category(), message);
    }

    std::map<int, Watch> watches_;
    int last_number_ = 0;
};

}
