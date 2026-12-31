#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif

#include "timer.h"

#ifdef _WIN32
#include <windows.h>
#else
#include <time.h>
#endif

double timer_now_ms(void)
{
#ifdef _WIN32
    LARGE_INTEGER freq;
    LARGE_INTEGER counter;
    if (QueryPerformanceFrequency(&freq) == 0 || QueryPerformanceCounter(&counter) == 0) {
        return 0.0;
    }
    return (double)counter.QuadPart * 1000.0 / (double)freq.QuadPart;
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0.0;
    }
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1000000.0;
#endif
}
