#ifndef ROSE_TIMER_H
#define ROSE_TIMER_H

#ifdef __cplusplus
extern "C" {
#endif

/* 返回单调时钟毫秒数；头文件不暴露 _POSIX_C_SOURCE 或平台头文件。 */
double timer_now_ms(void);

#ifdef __cplusplus
}
#endif

#endif
