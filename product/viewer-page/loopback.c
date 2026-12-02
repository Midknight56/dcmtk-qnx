#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <string.h>
#include <sys/socket.h>

/* The archive and worklist listeners ask the system for wildcard sockets. */
int bind(int fd, const struct sockaddr *address, socklen_t length)
{
    int (*system_bind)(int, const struct sockaddr *, socklen_t) =
        dlsym(RTLD_NEXT, "bind");
    if (system_bind == NULL) {
        errno = ENOSYS;
        return -1;
    }

    if (address != NULL && length >= sizeof(address->sa_family)) {
        if (address->sa_family == AF_INET && length >= sizeof(struct sockaddr_in)) {
            struct sockaddr_in local;
            memcpy(&local, address, sizeof(local));
            if (local.sin_addr.s_addr == htonl(INADDR_ANY))
                local.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
            if (local.sin_addr.s_addr == htonl(INADDR_LOOPBACK))
                return system_bind(fd, (const struct sockaddr *)&local, sizeof(local));
            errno = EADDRNOTAVAIL;
            return -1;
        }

        if (address->sa_family == AF_INET6 && length >= sizeof(struct sockaddr_in6)) {
            struct sockaddr_in6 local;
            memcpy(&local, address, sizeof(local));
            if (IN6_IS_ADDR_UNSPECIFIED(&local.sin6_addr))
                local.sin6_addr = in6addr_loopback;
            if (IN6_IS_ADDR_LOOPBACK(&local.sin6_addr))
                return system_bind(fd, (const struct sockaddr *)&local, sizeof(local));
            errno = EADDRNOTAVAIL;
            return -1;
        }
    }

    return system_bind(fd, address, length);
}
