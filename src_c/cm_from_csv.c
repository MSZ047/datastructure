/* cm_from_csv.c —— 读逐图预测 CSV，用 confusion_matrix 统计并导出（HJC Plan）
 * 输入 CSV 列：sample_id,true_id,pred_id（第一行可为表头，自动跳过）
 * 输出：混淆矩阵 CSV（带行/列合计） + 误分样本 CSV + 终端矩阵与易混类筛选
 * 用法：rose_engine cm-from-csv <predictions.csv> <cm_out.csv> <misclassified_out.csv> [true_id pred_id]
 * 例：  rose_engine cm-from-csv outputs/pred_deep_test_for_cm.csv outputs/cm_test.csv outputs/misclassified.csv 0 2
 * 全程静态数组 + fgets，零 malloc、零链表；入口由 src_c/main.c 统一分派。 */
#include "cm_from_csv.h"
#include "label_map.h"
#include "confusion_matrix.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static ConfusionMatrix g_cm;                 /* 放静态区，避免 30+ KB 结构体压在栈上 */
static char g_line[512];

int rose_cm_from_csv_run(int argc, char **argv)
{
    FILE *fp;
    char sid[SAMPLE_ID_MAX];
    int t, p, line_no = 0, bad = 0, filter_t = 0, filter_p = 2, n_mis, n_filter;

    if (argc < 4) {
        printf("用法: rose_engine cm-from-csv <predictions.csv> <cm_out.csv> <misclassified_out.csv> [true_id pred_id]\n");
        return 2;
    }
    if (argc >= 6) {
        filter_t = atoi(argv[4]);
        filter_p = atoi(argv[5]);
    }
    fp = fopen(argv[1], "r");
    if (fp == NULL) {
        printf("[错误] 打不开输入文件：%s\n", argv[1]);
        return 1;
    }
    cm_init(&g_cm);
    while (fgets(g_line, (int)sizeof(g_line), fp) != NULL) {
        line_no++;
        if (line_no == 1 && strncmp(g_line, "sample_id", 9) == 0) {
            continue;                        /* 跳过表头 */
        }
        if (g_line[0] == '\n' || g_line[0] == '\r' || g_line[0] == '\0') {
            continue;                        /* 跳过空行 */
        }
        /* sid 长度 SAMPLE_ID_MAX=24，最多读 23 个字符，与 common.h 保持一致 */
        if (sscanf(g_line, "%23[^,],%d,%d", sid, &t, &p) != 3) {
            bad++;
            printf("[跳过] 第 %d 行格式不符：%s", line_no, g_line);
            continue;
        }
        if (cm_add_sample(&g_cm, sid, t, p) != 0) {
            bad++;
            printf("[拒绝] 第 %d 行编号或类别越界：%s", line_no, g_line);
        }
    }
    fclose(fp);
    printf("[cm_from_csv] 输入 %s：合法 %d 行，非法/越界 %d 行\n", argv[1], g_cm.total, bad);
    if (g_cm.total == 0) {
        printf("[错误] 没有任何合法样本\n");
        return 1;
    }
    cm_print(&g_cm);

    if (cm_save_csv(&g_cm, argv[2]) != 0) {
        printf("[错误] 无法写出混淆矩阵 CSV：%s\n", argv[2]);
        return 1;
    }
    n_mis = cm_save_misclassified_csv(&g_cm, argv[3]);
    if (n_mis < 0) {
        printf("[错误] 无法写出误分 CSV：%s\n", argv[3]);
        return 1;
    }
    printf("[导出] 混淆矩阵 -> %s\n", argv[2]);
    printf("[导出] 误分清单 -> %s（%d 行）\n", argv[3], n_mis);

    n_filter = cm_filter_print(&g_cm, filter_t, filter_p);
    printf("[cm_from_csv] 完成：正确 %d / 总数 %d = %.2f%%\n",
           cm_correct(&g_cm), cm_total(&g_cm), cm_accuracy(&g_cm));
    return (bad == 0 && n_filter >= 0) ? 0 : 1;
}
