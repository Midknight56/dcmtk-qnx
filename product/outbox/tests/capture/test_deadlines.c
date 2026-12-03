#include "deadlines.h"

#include <assert.h>

int main(void) {
    struct deadlines result = {0};
    const int64_t first = 100 * PERIOD_NS;

    record_frame(&result, first, first + PERIOD_NS);
    record_frame(&result, first + PERIOD_NS, first + 5 * PERIOD_NS);
    record_frame(&result, first + 2 * PERIOD_NS, first + 5 * PERIOD_NS + 1);

    assert(result.frames == 3);
    assert(result.missed == 2);
    assert(result.worst_late_ns == 4 * PERIOD_NS);
    assert(result.worst_gap_ns == 4 * PERIOD_NS);

    struct deadlines on_time = {0};
    record_frame(&on_time, first, first);
    record_frame(&on_time, first + PERIOD_NS, first + PERIOD_NS + 1);
    assert(on_time.frames == 2);
    assert(on_time.missed == 0);
    assert(on_time.worst_late_ns == 1);
    assert(on_time.worst_gap_ns == PERIOD_NS + 1);
}
