/* test_cm.c —— HJC 模块自测实现（不依赖任何第三方库，由 rose_engine test-ds 调用）
 * 1) 检查 label_map 的越界保护（-1 / 5 / 99）与 "Black Sport" 拼写兼容；
 * 2) 用 5 张假样本（对 4 张、错 1 张：S0005 真实 0 黑斑病 -> 预测 2 干叶）
 *    先给出人工手算的 5×5 矩阵，再调用 confusion_matrix 比对，必须 100% 一致；
 * 3) 验证越界累加被拒绝、cm_add_sample 失败不改变矩阵、明细表满后不脏矩阵、
 *    空矩阵准确率为 0、误分导出与易混类筛选打印。
 * 入口：统一由 src_c/main.c 的 `rose_engine test-ds` 子命令调用，全部通过返回 0。 */
#include "test_cm.h"
#include "label_map.h"
#include "confusion_matrix.h"
#include <stdio.h>
#include <string.h>

static int g_pass = 0;
static int g_total = 0;

static void check(int ok, const char *what)
{
    g_total++;
    if (ok) {
        g_pass++;
    }
    printf("[%s] %s\n", ok ? "PASS" : "FAIL", what);
}

static int cm_equals(const ConfusionMatrix *m, const int expect[NUM_CLASSES][NUM_CLASSES])
{
    int r, c;
    for (r = 0; r < NUM_CLASSES; r++) {
        for (c = 0; c < NUM_CLASSES; c++) {
            if (m->cm[r][c] != expect[r][c]) {
                return 0;
            }
        }
    }
    return 1;
}

static void test_label_map(void)
{
    printf("==== 一、label_map：编号 <-> 名称 ====\n");
    check(strcmp(label_en(0), "Black Spot") == 0, "label_en(0) == \"Black Spot\"");
    check(strcmp(label_en(4), "Insect Hole") == 0, "label_en(4) == \"Insect Hole\"");
    check(strcmp(label_cn(1), "霜霉病") == 0, "label_cn(1) == \"霜霉病\"");
    check(strcmp(label_cn(4), "虫孔") == 0, "label_cn(4) == \"虫孔\"");
    /* 越界：-1、5、99 都必须拦住，不能读越界内存 */
    check(strcmp(label_en(-1), "UNKNOWN") == 0, "label_en(-1) == \"UNKNOWN\"（越界保护）");
    check(strcmp(label_en(5), "UNKNOWN") == 0, "label_en(5) == \"UNKNOWN\"（越界保护）");
    check(strcmp(label_en(99), "UNKNOWN") == 0, "label_en(99) == \"UNKNOWN\"（越界保护）");
    check(strcmp(label_cn(-1), "未知") == 0, "label_cn(-1) == \"未知\"（越界保护）");
    check(strcmp(label_cn(5), "未知") == 0, "label_cn(5) == \"未知\"（越界保护）");
    check(strcmp(label_cn(99), "未知") == 0, "label_cn(99) == \"未知\"（越界保护）");

    printf("---- label_from_en：大小写与拼写兼容 ----\n");
    check(label_from_en("Black Spot") == 0, "label_from_en(\"Black Spot\") == 0");
    check(label_from_en("black sport") == 0, "label_from_en(\"black sport\") == 0（兼容错拼）");
    check(label_from_en("BLACK SPORT") == 0, "label_from_en(\"BLACK SPORT\") == 0（大小写+错拼）");
    check(label_from_en("Downy Mildew") == 1, "label_from_en(\"Downy Mildew\") == 1");
    check(label_from_en("dry leaf") == 2, "label_from_en(\"dry leaf\") == 2");
    check(label_from_en("Healthy Leaf") == 3, "label_from_en(\"Healthy Leaf\") == 3");
    check(label_from_en("INSECT HOLE") == 4, "label_from_en(\"INSECT HOLE\") == 4");
    check(label_from_en("Black Sport ") == -1, "label_from_en(\"Black Sport \") == -1（多余空格不匹配）");
    check(label_from_en("Rose") == -1, "label_from_en(\"Rose\") == -1（未识别不猜类别）");
    check(label_from_en("") == -1, "label_from_en(\"\") == -1");
    check(label_from_en(NULL) == -1, "label_from_en(NULL) == -1");
}

static void test_confusion_matrix(void)
{
    ConfusionMatrix m, empty;
    /* 人工手算的期望矩阵（5 张假样本：对 4 张，错 1 张）：
     *   S0001 true=0 pred=0  -> cm[0][0]++
     *   S0002 true=1 pred=1  -> cm[1][1]++
     *   S0003 true=2 pred=2  -> cm[2][2]++
     *   S0004 true=3 pred=3  -> cm[3][3]++
     *   S0005 true=0 pred=2  -> cm[0][2]++   （唯一误分：黑斑病 -> 干叶）
     * 期望：对角线之和 = 4，总张数 = 5，准确率 = 4 / 5 * 100% = 80.00% */
    const int expect[NUM_CLASSES][NUM_CLASSES] = {
        {1, 0, 1, 0, 0},
        {0, 1, 0, 0, 0},
        {0, 0, 1, 0, 0},
        {0, 0, 0, 1, 0},
        {0, 0, 0, 0, 0}
    };
    const char *ids[5] = {"S0001", "S0002", "S0003", "S0004", "S0005"};
    const int trues[5] = {0, 1, 2, 3, 0};
    const int preds[5] = {0, 1, 2, 3, 2};
    int i, ok = 1, saved;

    printf("\n==== 二、confusion_matrix：5 张假样本手算比对 ====\n");
    cm_init(&m);
    check(m.total == 0 && m.sample_count == 0 && cm_correct(&m) == 0, "cm_init 后全为 0");
    for (i = 0; i < 5; i++) {
        if (cm_add_sample(&m, ids[i], trues[i], preds[i]) != 0) {
            ok = 0;
        }
    }
    check(ok, "5 张假样本逐张 cm_add_sample 成功");

    printf("---- 人工手算的期望矩阵 ----\n");
    printf("行0 黑斑病: 1 0 1 0 0 | 行1 霜霉病: 0 1 0 0 0 | 行2 干叶: 0 0 1 0 0 | 行3 健康叶: 0 0 0 1 0 | 行4 虫孔: 0 0 0 0 0\n");
    printf("---- 程序实际矩阵 ----");
    cm_print(&m);

    check(cm_equals(&m, expect), "实际 5×5 矩阵与手算期望矩阵逐格一致（25/25）");
    check(cm_correct(&m) == 4, "对角线之和 == 4");
    check(cm_total(&m) == 5, "总张数 == 5（= 25 格之和）");
    check(cm_total(&m) == 4 + 1, "总张数 == 正确 4 + 误分 1");
    check(cm_accuracy(&m) > 79.999 && cm_accuracy(&m) < 80.001, "准确率 == 80.00%（4/5）");
    check(cm_misclassified_count(&m) == 1, "误分样本数 == 1");

    printf("---- 越界累加必须被拒绝，且不改变任何计数 ----\n");
    check(cm_add(&m, -1, 0) == -1, "cm_add(-1, 0) 返回 -1");
    check(cm_add(&m, 5, 0) == -1, "cm_add(5, 0) 返回 -1");
    check(cm_add(&m, 0, 99) == -1, "cm_add(0, 99) 返回 -1");
    check(cm_add(&m, -1, -1) == -1, "cm_add(-1, -1) 返回 -1");
    check(m.total == 5 && cm_equals(&m, expect), "非法累加后 total 仍为 5，矩阵未变");

    printf("---- cm_add_sample 失败必须原子：矩阵、total、sample_count 均不变 ----\n");
    check(cm_add_sample(&m, NULL, 0, 2) == -1, "cm_add_sample(NULL 编号) 返回 -1");
    check(m.total == 5 && m.sample_count == 5 && cm_equals(&m, expect),
          "编号为 NULL 后 total=5、sample_count=5、矩阵未变");
    check(cm_add_sample(&m, "S0006", -1, 2) == -1, "cm_add_sample(true=-1) 返回 -1");
    check(cm_add_sample(&m, "S0006", 0, 5) == -1, "cm_add_sample(pred=5) 返回 -1");
    check(m.total == 5 && m.sample_count == 5 && cm_equals(&m, expect),
          "非法类别登记失败后 total=5、sample_count=5、矩阵未变");

    printf("---- 明细表满 MAX_SAMPLES 后第 MAX_SAMPLES+1 张被拒绝且不脏矩阵 ----\n");
    {
        static ConfusionMatrix full;
        int j;
        cm_init(&full);
        for (j = 0; j < MAX_SAMPLES; j++) {
            if (cm_add_sample(&full, "SFULL", 0, 0) != 0) {
                break;
            }
        }
        check(j == MAX_SAMPLES && full.total == MAX_SAMPLES && full.sample_count == MAX_SAMPLES,
              "填满 MAX_SAMPLES 条明细成功");
        check(cm_add_sample(&full, "SOVER", 0, 2) == -1,
              "第 MAX_SAMPLES+1 条 cm_add_sample 返回 -1");
        check(full.total == MAX_SAMPLES && full.sample_count == MAX_SAMPLES &&
              full.cm[0][0] == MAX_SAMPLES && full.cm[0][2] == 0,
              "超容量失败后 total/sample_count/矩阵均未被污染");
    }

    printf("---- 空矩阵边界 ----\n");
    cm_init(&empty);
    check(cm_accuracy(&empty) == 0.0, "空矩阵准确率为 0.0（不发生除零）");

    printf("---- 易混类筛选打印（现场改参数演示：true=0, pred=2）----\n");
    check(cm_filter_print(&m, 0, 2) == 1, "cm_filter_print(0, 2) 命中 1 张（S0005）");
    check(cm_filter_print(&m, 3, 0) == 0, "cm_filter_print(3, 0) 命中 0 张");
    check(cm_filter_print(&m, -1, 0) == -1, "cm_filter_print(-1, 0) 参数越界返回 -1");

    printf("---- 导出 CSV（outputs/ 目录需已存在）----\n");
    check(cm_save_csv(&m, "outputs/cm_selftest_fake.csv") == 0, "cm_save_csv -> outputs/cm_selftest_fake.csv");
    saved = cm_save_misclassified_csv(&m, "outputs/misclassified_selftest.csv");
    check(saved == 1, "cm_save_misclassified_csv 写出 1 行（S0005）");
}

int rose_selftest_run(void)
{
    g_pass = 0;
    g_total = 0;
    test_label_map();
    test_confusion_matrix();
    printf("\n==== 自测汇总：%d / %d 通过 ====\n", g_pass, g_total);
    if (g_pass == g_total) {
        printf("ALL TESTS PASSED\n");
        return 0;
    }
    printf("TESTS FAILED\n");
    return 1;
}
