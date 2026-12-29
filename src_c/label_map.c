/* label_map.c —— 类别编号映射（HJC Plan 模块一，约 50 行） */
#include "label_map.h"
#include <ctype.h>
#include <string.h>

#define UNKNOWN_ID (-1)

/* 下标就是类别编号 0..4，来源为任务书英文目录名 */
static const char *EN_NAMES[NUM_CLASSES] = {
    "Black Spot", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"
};
static const char *CN_NAMES[NUM_CLASSES] = {
    "黑斑病", "霜霉病", "干叶", "健康叶", "虫孔"
};

/* 原始 Test 目录里黑斑病被错拼成 "Black Sport"（Train 目录拼写正确），
 * 这里作为别名兼容；只影响“名字 -> 编号”的识别，不改变显示用的规范英文名。 */
static const char *EN_ALIASES[NUM_CLASSES] = {
    "Black Sport", "Downy Mildew", "Dry Leaf", "Healthy Leaf", "Insect Hole"
};

const char *label_en(int id)
{
    if (id < 0 || id >= NUM_CLASSES) {
        return "UNKNOWN";
    }
    return EN_NAMES[id];
}

const char *label_cn(int id)
{
    if (id < 0 || id >= NUM_CLASSES) {
        return "未知";
    }
    return CN_NAMES[id];
}

/* 逐字符忽略大小写比较；只有两边同时结束才算相等 */
static int same_name(const char *a, const char *b)
{
    while (*a != '\0' && *b != '\0') {
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) {
            return 0;
        }
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

int label_from_en(const char *s)
{
    int i;
    if (s == NULL) {
        return UNKNOWN_ID;
    }
    for (i = 0; i < NUM_CLASSES; i++) {
        if (same_name(s, EN_NAMES[i]) || same_name(s, EN_ALIASES[i])) {
            return i;
        }
    }
    return UNKNOWN_ID;
}
