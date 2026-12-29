#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

#include "common.h"
#include "test_cm.h"
#include "cm_from_csv.h"

static void print_usage(void) {
    puts("rose_engine (C11 core scaffold v0.1)");
    puts("Usage: rose_engine <subcommand> [options]");
    puts("Subcommands:");
    puts("  test-ds        数据结构单测（label_map + confusion_matrix 自测）");
    puts("  cm-from-csv    <predictions.csv> <cm_out.csv> <misclassified_out.csv> [true_id pred_id]");
    puts("Planned subcommands:");
    puts("  test-ae        任务书 A-E 手算验收");
    puts("  verify-equiv   Full Sort vs Max-Heap 等价性核验");
    puts("  select-k       验证集选 K");
    puts("  predict-one    单图预测（JSON）");
    puts("  predict-batch  批量预测与混淆矩阵");
    puts("  bench          性能基准（3 次计时中位数）");
    puts("  dump-vec       按 sample_id 打印向量前几维");
    puts("  graph-analyze  [可选] 混淆图分析");
}

int main(int argc, char **argv) {
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8);
#endif
    if (argc >= 2 && (strcmp(argv[1], "--version") == 0 || strcmp(argv[1], "-v") == 0)) {
        printf("rose_engine 0.1.0 (NUM_CLASSES=%d, DIST_EPS=%.0e)\n", NUM_CLASSES, DIST_EPS);
        return 0;
    }

    if (argc < 2 || strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0) {
        print_usage();
        return 0;
    }

    if (strcmp(argv[1], "test-ds") == 0) {
        return rose_selftest_run();
    }
    if (strcmp(argv[1], "cm-from-csv") == 0) {
        return rose_cm_from_csv_run(argc - 1, argv + 1);
    }

    fprintf(stderr, "Subcommand '%s' is not implemented yet (D1 scaffold).\n", argv[1]);
    return 1;
}
