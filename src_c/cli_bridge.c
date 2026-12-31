/*
 * cli_bridge.c —— LWF 负责的 CLI handler 薄桥接。
 *
 * CHY 的 main.c 只负责解析参数；这里把 LWF 的三个 handler 转给 test_suite.c。
 * 其余 CLI handler 由 engine_bridge.c / ds_selftest.c 等真实实现提供，
 * 正式构建不再链接 tests/stub_handlers.c。
 */
#include "cli_handlers.h"
#include "test_suite.h"

int cli_handle_test_ae(const CliTestAeOpts *opts) {
    return test_suite_run_test_ae(opts);
}

int cli_handle_verify_equiv(const CliVerifyEquivOpts *opts) {
    return test_suite_run_verify_equiv(opts);
}

int cli_handle_select_k(const CliSelectKOpts *opts) {
    return test_suite_run_select_k(opts);
}
