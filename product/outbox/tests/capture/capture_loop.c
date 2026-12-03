#include "deadlines.h"

#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <time.h>
#include <unistd.h>

enum {
    FRAME_BYTES = 1024 * 1024,
    RING_SLOTS = 16,
    CAPTURE_PRIORITY = 20,
    RED_PRIORITY = 8,
    HOG_PRIORITY = 11,
    HOG_THREADS = 2,
    PULSE_CODE = _PULSE_CODE_MINAVAIL
};

#define NS_PER_SECOND INT64_C(1000000000)

static void check(int error, const char *operation) {
    if (!error) return;
    fprintf(stderr, "%s, %s\n", operation, strerror(error));
    exit(EXIT_FAILURE);
}

static int64_t now_ns(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) == -1) check(errno, "Read capture clock");
    return (int64_t)now.tv_sec * NS_PER_SECOND + now.tv_nsec;
}

static struct timespec timespec_from_ns(int64_t ns) {
    return (struct timespec){ns / NS_PER_SECOND, ns % NS_PER_SECOND};
}

static void sleep_until(int64_t ns) {
    const struct timespec target = timespec_from_ns(ns);
    int status;
    do {
        status = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL);
    } while (status == EINTR);
    check(status, "Wait between load bursts");
}

struct load {
    int64_t start;
    int64_t end;
};

static void *hog(void *argument) {
    const struct load *load = argument;
    for (int64_t burst = load->start; burst < load->end; burst += 10 * PERIOD_NS) {
        sleep_until(burst);
        while (now_ns() < burst + 4 * PERIOD_NS) {
            /* Keep this thread runnable for the load burst. */
        }
    }
    return NULL;
}

static void start_load(pthread_t threads[HOG_THREADS], struct load *load) {
    pthread_attr_t attr;
    const struct sched_param params = {.sched_priority = HOG_PRIORITY};
    check(pthread_attr_init(&attr), "Set up load threads");
    check(pthread_attr_setschedpolicy(&attr, SCHED_FIFO), "Set load policy");
    check(pthread_attr_setschedparam(&attr, &params), "Set load priority");
    check(pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED), "Apply load policy");
    for (int i = 0; i < HOG_THREADS; ++i) {
        check(pthread_create(&threads[i], &attr, hog, load), "Start load thread");
    }
    check(pthread_attr_destroy(&attr), "Release load thread settings");
}

static void verify_sender(pid_t pid, int priority, int red, int loaded) {
    /* The device service starts the sender as its only extra thread. */
    struct sched_param sender;
    const int policy = SchedGet(pid, 2, &sender);
    if (policy == -1) check(errno, "Read outbox sender scheduling");
    if ((red && (priority >= sender.sched_priority || HOG_PRIORITY <= priority)) ||
        (!red && (priority <= sender.sched_priority || (loaded && HOG_PRIORITY >= priority)))) {
        check(EINVAL, "Capture and sender priorities are out of order");
    }
}

static long number(const char *text, long maximum) {
    char *end;
    errno = 0;
    const long value = strtol(text, &end, 10);
    if (errno || end == text || *end || value < 1 || value > maximum) {
        check(EINVAL, "Invalid capture argument");
    }
    return value;
}

/* Keep the full frame copy even when a slot is overwritten later. */
static void *(*volatile copy_frame)(void *, const void *, size_t) = memcpy;

int main(int argc, char **argv) {
    /* "red": low priority under the load threads. "loaded": normal priority
       under the same load threads, so the two differ only in priority. */
    if (argc > 4 || (argc == 4 && strcmp(argv[3], "red") != 0 && strcmp(argv[3], "loaded") != 0)) {
        check(EINVAL, "Usage: capture_loop [seconds [sender_pid [red|loaded]]]");
    }
    const int seconds = argc >= 2 ? (int)number(argv[1], 3600) : 600;
    const int frames = seconds * 100;
    const int loaded = argc == 4;
    const int red = loaded && strcmp(argv[3], "red") == 0;
    const int priority = red ? RED_PRIORITY : CAPTURE_PRIORITY;
    if (argc >= 3) verify_sender((pid_t)number(argv[2], INT_MAX), priority, red, loaded);

    unsigned char *source = malloc(FRAME_BYTES);
    unsigned char *ring = malloc(RING_SLOTS * FRAME_BYTES);
    if (!source || !ring) check(ENOMEM, "Allocate capture buffers");
    memset(source, 0xa5, FRAME_BYTES);
    memset(ring, 0, RING_SLOTS * FRAME_BYTES);

    const struct sched_param capture = {.sched_priority = priority};
    check(pthread_setschedparam(pthread_self(), SCHED_FIFO, &capture), "Set capture priority");
    const int channel = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);
    if (channel == -1) check(errno, "Create capture channel");
    const int connection = ConnectAttach(0, 0, channel, _NTO_SIDE_CHANNEL, 0);
    if (connection == -1) check(errno, "Connect capture timer");
    struct sigevent event;
    SIGEV_PULSE_INIT(&event, connection, priority, PULSE_CODE, 0);
    timer_t timer;
    if (timer_create(CLOCK_MONOTONIC, &event, &timer) == -1) {
        check(errno, "Create capture timer");
    }

    const int64_t first = now_ns() + 25 * PERIOD_NS;
    struct load load = {first, first + frames * PERIOD_NS};
    pthread_t threads[HOG_THREADS];
    if (loaded) start_load(threads, &load);
    struct deadlines stats = {0};
    for (int i = 0; i < frames; ++i) {
        const int64_t release = first + i * PERIOD_NS;
        /* Absolute releases keep timer rounding from adding up over the run. */
        const struct itimerspec tick = {.it_value = timespec_from_ns(release)};
        if (timer_settime(timer, TIMER_ABSTIME, &tick, NULL) == -1) {
            check(errno, "Arm capture timer");
        }
        struct _pulse pulse;
        int received;
        do {
            received = MsgReceivePulse(channel, &pulse, sizeof(pulse), NULL);
        } while (received == -1 && errno == EINTR);
        if (received == -1) check(errno, "Receive capture pulse");
        if (pulse.code != PULSE_CODE) check(EINVAL, "Unexpected capture pulse");

        copy_frame(ring + (i % RING_SLOTS) * FRAME_BYTES, source, FRAME_BYTES);
        const int64_t done = now_ns();
        if (done < release) check(EINVAL, "Capture completed before its release");
        record_frame(&stats, release, done);
        if (i == 0 && (puts("READY") == EOF || fflush(stdout) == EOF)) {
            check(errno, "Report capture start");
        }
    }

    if (timer_delete(timer) == -1) check(errno, "Stop capture timer");
    if (loaded) {
        for (int i = 0; i < HOG_THREADS; ++i) {
            check(pthread_join(threads[i], NULL), "Join load thread");
        }
    }
    printf("RESULT %d %d %" PRId64 " %" PRId64 "\n",
           stats.frames, stats.missed, stats.worst_late_ns, stats.worst_gap_ns);
    free(ring);
    free(source);
    return EXIT_SUCCESS;
}
