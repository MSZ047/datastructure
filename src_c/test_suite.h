#ifndef ROSE_TEST_SUITE_H
#define ROSE_TEST_SUITE_H

#include "cli_handlers.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * LWF 的算法验收入口（由 cli_bridge.c 接到 CHY 的 CLI handler）。
 * 每个函数只做对应子命令的完整流程，返回 0 表示成功，非 0 表示失败。
 */
int test_suite_run_test_ae(const CliTestAeOpts *opts);
int test_suite_run_verify_equiv(const CliVerifyEquivOpts *opts);
int test_suite_run_select_k(const CliSelectKOpts *opts);

#ifdef __cplusplus
}
#endif

#endif /* ROSE_TEST_SUITE_H */
