/* label_map.h —— 0~4 五个类别编号与中英文名称的统一映射（HJC Plan 模块一）
 * 纯静态常量表，不涉及 malloc / 链表 / 复杂指针；越界编号一律安全返回占位名。 */
#ifndef LABEL_MAP_H
#define LABEL_MAP_H

#include "common.h"             /* NUM_CLASSES = 5，类别数与全工程共用 */

/* 编号 -> 英文名；id 不在 0..4 时返回 "UNKNOWN" */
const char *label_en(int id);

/* 编号 -> 中文名；id 不在 0..4 时返回 "未知" */
const char *label_cn(int id);

/* 英文类别名/目录名 -> 编号；不区分大小写，兼容拼写错误 "Black Sport"；
 * 未识别（含空串、NULL）返回 -1，绝不猜一个默认类别。 */
int label_from_en(const char *s);

#endif /* LABEL_MAP_H */
