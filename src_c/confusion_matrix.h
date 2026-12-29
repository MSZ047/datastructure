/* confusion_matrix.h —— 5×5 混淆矩阵、准确率与误分样本（HJC Plan 模块二）
 * 只用二维数组、一维数组和 for 循环：零 malloc、零链表、零指针算术。
 * 行 = 真实类别，列 = 预测类别，cm[r][c] = 真实为 r 被判成 c 的张数。 */
#ifndef CONFUSION_MATRIX_H
#define CONFUSION_MATRIX_H

#include "label_map.h"          /* NUM_CLASSES = 5 */

#define MAX_SAMPLES      1024   /* 单次统计最多登记的样本数（测试集 491 张，留足余量） */
#define MAX_MISCLASSIFIED 512   /* 合理上限：误分数不可能超过样本数 */
#define SAMPLE_ID_LEN     32    /* "S0036" 等编号的最大长度（含结尾 '\0'） */

typedef struct {
    int cm[NUM_CLASSES][NUM_CLASSES];        /* 5×5 计数表 */
    int total;                               /* 合法累加的总张数 = 25 格之和 */
    int sample_count;                        /* 已登记明细的样本数 */
    char sample_ids[MAX_SAMPLES][SAMPLE_ID_LEN]; /* 逐张编号，供筛选打印/导出误分 */
    unsigned char true_ids[MAX_SAMPLES];     /* 逐张真实编号 0..4 */
    unsigned char pred_ids[MAX_SAMPLES];     /* 逐张预测编号 0..4 */
} ConfusionMatrix;

/* 1. 清零：cm[r][c] = 0，total = 0，sample_count = 0 */
void cm_init(ConfusionMatrix *m);

/* 2. 累加：先检查 true_id / pred_id 都在 0..4 内，再 cm[true_id][pred_id]++；
 *    返回 0 表示成功，-1 表示越界（矩阵与 total 均不改变）。 */
int cm_add(ConfusionMatrix *m, int true_id, int pred_id);

/* 登记一张样本（编号 + 真实/预测）：内部调用 cm_add 并保存明细，
 * 供误分导出、按类对筛选与逐样本核对使用；越界或已满返回 -1。 */
int cm_add_sample(ConfusionMatrix *m, const char *sample_id, int true_id, int pred_id);

/* 3. 统计：对角线之和（正确数）、总张数、准确率（百分数，total=0 时返回 0.0） */
int cm_correct(const ConfusionMatrix *m);
int cm_total(const ConfusionMatrix *m);
double cm_accuracy(const ConfusionMatrix *m);

/* 4. 导出：cm_save_csv() 把 0..4 行列（加行/列合计）写入 CSV；
 *    cm_save_misclassified_csv() 把判错的样本导出为 CSV。成功返回 0，失败 -1。 */
int cm_save_csv(const ConfusionMatrix *m, const char *path);
int cm_save_misclassified_csv(const ConfusionMatrix *m, const char *path);
int cm_misclassified_count(const ConfusionMatrix *m);

/* 筛选打印某一对易混类（如 true=0, pred=2）的样本编号；返回条数，参数越界返回 -1 */
int cm_filter_print(const ConfusionMatrix *m, int true_id, int pred_id);

/* 在终端打印矩阵、正确数、总数与准确率（带中英文类名） */
void cm_print(const ConfusionMatrix *m);

#endif /* CONFUSION_MATRIX_H */
