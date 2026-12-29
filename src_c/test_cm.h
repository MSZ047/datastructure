/* test_cm.h —— HJC 模块自测入口，统一挂到 rose_engine test-ds 子命令 */
#ifndef TEST_CM_H
#define TEST_CM_H

/* 运行 label_map / confusion_matrix 自测：
 * 全部通过返回 0，任一失败返回 1；不依赖第三方库，也不需要独立 main()。 */
int rose_selftest_run(void);

#endif /* TEST_CM_H */
