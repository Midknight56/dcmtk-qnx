cmake_minimum_required(VERSION 3.16)
project(QnxToolchainTest LANGUAGES C CXX)

find_library(SOCKET_LIBRARY NAMES socket REQUIRED)

include(CheckCSourceCompiles)
include(CheckCXXSourceCompiles)
set(socket_probe [=[
#define _POSIX_C_SOURCE 200809L
#include <netdb.h>
#include <string.h>

int main()
{
    char host[32];
    struct addrinfo *result = 0;
    strlcpy(host, "localhost", sizeof(host));
    if (getaddrinfo(host, "104", 0, &result) != 0)
        return 1;
    freeaddrinfo(result);
    return 0;
}
]=])
check_c_source_compiles("${socket_probe}" SOCKET_C_LINKS)
check_cxx_source_compiles("${socket_probe}" SOCKET_CXX_LINKS)

if(NOT SOCKET_C_LINKS OR NOT SOCKET_CXX_LINKS)
    message(FATAL_ERROR "The socket probe must link in both C and C++.")
endif()
