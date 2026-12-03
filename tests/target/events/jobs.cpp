#include "../../../product/outbox/resmgr/completions.h"

#include <cassert>
#include <cerrno>
#include <iostream>
#include <utility>
#include <vector>

int main() {
    dicom::device::CompletionJobs<int> jobs;
    std::vector<std::pair<int, int>> pulses;
    const auto deliver = [&pulses](int endpoint, int value) {
        pulses.emplace_back(endpoint, value);
        return endpoint != 9;
    };

    const int first = jobs.subscribe(1);
    const int second = jobs.subscribe(2);
    assert(first > 0 && second > first);
    assert(jobs.bind(first, "2.25.1"));
    assert(!jobs.bind(first, "2.25.1"));
    try {
        jobs.bind(first, "2.25.2");
        assert(false);
    } catch (const std::system_error& error) {
        assert(error.code().value() == EBUSY);
    }
    assert(jobs.bind(second, "2.25.2"));
    jobs.rollback(second);
    jobs.complete("2.25.2", true, deliver);
    assert(pulses.empty());
    assert(jobs.bind(second, "2.25.1"));
    jobs.complete("2.25.1", false, deliver);
    assert((pulses == std::vector<std::pair<int, int>>{{1, -first}, {2, -second}}));
    jobs.remove(first);
    jobs.complete("2.25.1", true, deliver);
    jobs.complete("2.25.1", true, deliver);
    assert(pulses.size() == 3 && pulses.back() == std::make_pair(2, second));
    jobs.remove(second);
    assert(jobs.size() == 0);

    const int departed = jobs.subscribe(9);
    assert(jobs.bind(departed, "2.25.3"));
    jobs.complete("2.25.3", false, deliver);
    jobs.complete("2.25.3", true, deliver);
    assert(pulses.size() == 4 && pulses.back() == std::make_pair(9, -departed));
    assert(jobs.size() == 0);
    std::cout << "PASS completion numbers, retry, replay protection and close cleanup\n";
}
