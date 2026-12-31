/*
 * cli_bridge.c —— LWF 负责的 CLI handler 薄桥接。
 *
 * CHY 的 main.c 只负责解析参数；这里把 LWF 的三个 handler 转给 test_suite.c。
 * XDH/HJC 尚未合并的其它 handler 仍由 tests/stub_handlers.c 提供（临时保留）。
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
