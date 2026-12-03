#include "../../../product/outbox/resmgr/events.h"

#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <unistd.h>

int main() {
    const int fd = open("/dev/dicom/outbox", O_WRONLY);
    const int channel = ChannelCreate(_NTO_CHF_PRIVATE);
    const int connection = channel == -1 ? -1 : ConnectAttach(0, 0, channel, _NTO_SIDE_CHANNEL, 0);
    if (fd == -1 || connection == -1) return 1;
    dicom::device::CompletionRequest request{};
    SIGEV_PULSE_INIT(&request.event, connection, SIGEV_PULSE_PRIO_INHERIT, dicom::device::completion_code, 0);
    request.event.sigev_notify |= SIGEV_FLAG_SIVAL_INT;
    SIGEV_MAKE_UPDATEABLE(&request.event);
    if (MsgRegisterEvent(&request.event, fd) == -1) return 2;
    const int result = devctl(fd, dicom::device::register_completion, &request, sizeof(request), nullptr);
    if (result != 0 || request.number <= 0) {
        std::fprintf(stderr, "Completion subscription returned %d\n", result);
        return 3;
    }
    std::_Exit(0);
}
