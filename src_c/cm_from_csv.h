/* cm_from_csv.h —— 读逐图预测 CSV 并用 confusion_matrix 统计导出
 * 统一挂到 rose_engine cm-from-csv 子命令，不再单独编译独立 main()。 */
#ifndef CM_FROM_CSV_H
#define CM_FROM_CSV_H

/* 参数与独立命令行一致：
 *   rose_engine cm-from-csv <predictions.csv> <cm_out.csv> <misclassified_out.csv> [true_id pred_id]
 * 返回 0 成功；1 输入/输出错误或存在非法行；2 参数个数不足。 */
int rose_cm_from_csv_run(int argc, char **argv);

#endif /* CM_FROM_CSV_H */
