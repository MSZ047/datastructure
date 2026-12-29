/* confusion_matrix.c —— 5×5 混淆矩阵实现（HJC Plan 模块二，纯数组 + for 循环） */
#include "confusion_matrix.h"
#include <stdio.h>

/* 把样本编号拷进定长字符数组，最多 SAMPLE_ID_MAX-1 个字符，结尾补 '\0' */
static void copy_id(char *dst, const char *src)
{
    int i = 0;
    if (src != NULL) {
        while (i < SAMPLE_ID_MAX - 1 && src[i] != '\0') {
            dst[i] = src[i];
            i++;
        }
    }
    dst[i] = '\0';
}

/* 1. 清零 */
void cm_init(ConfusionMatrix *m)
{
    int r, c;
    if (m == NULL) {
        return;
    }
    for (r = 0; r < NUM_CLASSES; r++) {
        for (c = 0; c < NUM_CLASSES; c++) {
            m->cm[r][c] = 0;
        }
    }
    m->total = 0;
    m->sample_count = 0;
}

/* 2. 累加：越界值一律拒绝，防止写坏数组 */
int cm_add(ConfusionMatrix *m, int true_id, int pred_id)
{
    if (m == NULL) {
        return -1;
    }
    if (true_id < 0 || true_id >= NUM_CLASSES) {
        return -1;
    }
    if (pred_id < 0 || pred_id >= NUM_CLASSES) {
        return -1;
    }
    m->cm[true_id][pred_id]++;
    m->total++;
    return 0;
}

int cm_add_sample(ConfusionMatrix *m, const char *sample_id, int true_id, int pred_id)
{
    int idx;
    /* 先完成全部检查，任何一项失败都直接返回，保证矩阵与计数保持不变 */
    if (m == NULL || sample_id == NULL || m->sample_count >= MAX_SAMPLES) {
        return -1;
    }
    if (true_id < 0 || true_id >= NUM_CLASSES ||
        pred_id < 0 || pred_id >= NUM_CLASSES) {
        return -1;
    }
    if (cm_add(m, true_id, pred_id) != 0) {
        return -1;                           /* 双重保护：cm_add 失败时尚未写入明细 */
    }
    idx = m->sample_count;
    copy_id(m->sample_ids[idx], sample_id);
    m->true_ids[idx] = (unsigned char)true_id;
    m->pred_ids[idx] = (unsigned char)pred_id;
    m->sample_count++;
    return 0;
}

/* 3. 统计：正确数、总数、准确率 */
int cm_correct(const ConfusionMatrix *m)
{
    int r, sum = 0;
    if (m == NULL) {
        return 0;
    }
    for (r = 0; r < NUM_CLASSES; r++) {
        sum += m->cm[r][r];
    }
    return sum;
}

int cm_total(const ConfusionMatrix *m)
{
    return (m == NULL) ? 0 : m->total;
}

double cm_accuracy(const ConfusionMatrix *m)
{
    int total = cm_total(m);
    if (total <= 0) {
        return 0.0;                          /* 空矩阵不发散，直接返回 0.0 */
    }
    return (double)cm_correct(m) / (double)total * 100.0;
}

int cm_misclassified_count(const ConfusionMatrix *m)
{
    int i, n = 0;
    if (m == NULL) {
        return 0;
    }
    for (i = 0; i < m->sample_count; i++) {
        if (m->true_ids[i] != m->pred_ids[i]) {
            n++;
        }
    }
    return n;
}

/* 4a. 导出混淆矩阵 CSV：表头 + 5 行 0..4 + 列合计行 */
int cm_save_csv(const ConfusionMatrix *m, const char *path)
{
    FILE *fp;
    int r, c, row_sum, col_sum;
    if (m == NULL || path == NULL) {
        return -1;
    }
    fp = fopen(path, "w");
    if (fp == NULL) {
        return -1;
    }
    fprintf(fp, "true\\pred,0,1,2,3,4,row_total\n");
    for (r = 0; r < NUM_CLASSES; r++) {
        row_sum = 0;
        fprintf(fp, "%d", r);
        for (c = 0; c < NUM_CLASSES; c++) {
            fprintf(fp, ",%d", m->cm[r][c]);
            row_sum += m->cm[r][c];
        }
        fprintf(fp, ",%d\n", row_sum);
    }
    fprintf(fp, "col_total");
    for (c = 0; c < NUM_CLASSES; c++) {
        col_sum = 0;
        for (r = 0; r < NUM_CLASSES; r++) {
            col_sum += m->cm[r][c];
        }
        fprintf(fp, ",%d", col_sum);
    }
    fprintf(fp, ",%d\n", m->total);
    fclose(fp);
    return 0;
}

/* 4b. 导出误分样本 CSV：只写 true_id != pred_id 的行（带中英文名）；
 *     成功返回写入的误分张数 n（>=0），打不开文件返回 -1。 */
int cm_save_misclassified_csv(const ConfusionMatrix *m, const char *path)
{
    FILE *fp;
    int i, n = 0;
    if (m == NULL || path == NULL) {
        return -1;
    }
    fp = fopen(path, "w");
    if (fp == NULL) {
        return -1;
    }
    fprintf(fp, "sample_id,true_id,true_en,true_zh,pred_id,pred_en,pred_zh\n");
    for (i = 0; i < m->sample_count; i++) {
        int t = (int)m->true_ids[i];
        int p = (int)m->pred_ids[i];
        if (t != p) {
            fprintf(fp, "%s,%d,%s,%s,%d,%s,%s\n", m->sample_ids[i],
                    t, label_en(t), label_cn(t), p, label_en(p), label_cn(p));
            n++;
        }
    }
    fclose(fp);
    return n;
}

/* 4c. 现场改参数演示：只打印 true_id -> pred_id 这一对易混类的样本编号 */
int cm_filter_print(const ConfusionMatrix *m, int true_id, int pred_id)
{
    int i, n = 0;
    if (m == NULL || true_id < 0 || true_id >= NUM_CLASSES || pred_id < 0 || pred_id >= NUM_CLASSES) {
        printf("[筛选] 参数越界：true_id=%d pred_id=%d（应为 0..4）\n", true_id, pred_id);
        return -1;
    }
    printf("[筛选] true=%d(%s) -> pred=%d(%s)：\n", true_id, label_cn(true_id), pred_id, label_cn(pred_id));
    for (i = 0; i < m->sample_count; i++) {
        if ((int)m->true_ids[i] == true_id && (int)m->pred_ids[i] == pred_id) {
            printf("    %s\n", m->sample_ids[i]);
            n++;
        }
    }
    printf("[筛选] 共 %d 张（%d 格计数=%d）\n", n, true_id * NUM_CLASSES + pred_id, m->cm[true_id][pred_id]);
    return n;
}

void cm_print(const ConfusionMatrix *m)
{
    int r, c, row_sum;
    if (m == NULL) {
        return;
    }
    printf("\n真实\\预测 |");
    for (c = 0; c < NUM_CLASSES; c++) {
        printf(" %d %-11s |", c, label_en(c));
    }
    printf(" 行合计\n");
    for (r = 0; r < NUM_CLASSES; r++) {
        row_sum = 0;
        printf("%d %-9s |", r, label_cn(r));
        for (c = 0; c < NUM_CLASSES; c++) {
            printf(" %11d |", m->cm[r][c]);
            row_sum += m->cm[r][c];
        }
        printf(" %6d\n", row_sum);
    }
    printf("\n正确数（对角线之和）= %d，总张数 = %d，准确率 = %.2f%%（误分 %d 张）\n",
           cm_correct(m), cm_total(m), cm_accuracy(m), cm_misclassified_count(m));
}
