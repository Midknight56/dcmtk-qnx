#ifndef CAPTURE_DEADLINES_H
#define CAPTURE_DEADLINES_H

#include <stdint.h>

#define PERIOD_NS INT64_C(10000000)

struct deadlines {
    int frames;
    int missed;
    int64_t worst_late_ns;
    int64_t worst_gap_ns;
    int64_t previous_ns;
};

static inline void record_frame(struct deadlines *stats, int64_t release, int64_t done) {
    const int64_t late = done - release;
    const int64_t gap = done - stats->previous_ns;
    if (late > PERIOD_NS) ++stats->missed;
    if (late > stats->worst_late_ns) stats->worst_late_ns = late;
    if (stats->frames && gap > stats->worst_gap_ns) stats->worst_gap_ns = gap;
    stats->previous_ns = done;
    ++stats->frames;
}

#endif
