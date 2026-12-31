/*
 * test_confusion_graph.c —— ★ConfusionGraph 独立单元测试
 *
 * 覆盖：边权守恒、BFS 可达跳数区分（直接/间接/不可达）、有环防死循环与互混识别、
 * 全对角零误分空图边界，以及每用例 cg_free 后的内存释放（ASan/LSan 下验证零泄漏）。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "confusion_graph.h"

static int g_pass = 0;
static int g_fail = 0;

static void check(int ok, const char *what)
{
    if (ok) {
        g_pass++;
        printf("[PASS] %s\n", what);
    } else {
        g_fail++;
        printf("[FAIL] %s\n", what);
    }
}

static void cm_zero(int cm[NUM_CLASSES][NUM_CLASSES])
{
    memset(cm, 0, sizeof(int) * NUM_CLASSES * NUM_CLASSES);
}

/* 1. 边权守恒：非对称矩阵 build → 守恒成立；篡改 total 后不成立；恢复后再次成立。 */
static void test_conservation(void)
{
    int cm[NUM_CLASSES][NUM_CLASSES];
    cm_zero(cm);
    cm[0][0] = 50; cm[0][2] = 7;  cm[0][4] = 1;
    cm[1][1] = 40; cm[1][4] = 3;
    cm[2][2] = 30; cm[2][0] = 2;  cm[2][3] = 5;
    cm[3][3] = 20;
    cm[4][4] = 10; cm[4][2] = 4;

    ConfusionGraph g;
    memset(&g, 0, sizeof(g));
    check(cg_build_from_cm(&g, CG_AS_CM(cm)) == 0, "conservation: cg_build_from_cm 返回 0");
    check(g.num_edges == 6, "conservation: 非对角非零格 6 个 -> num_edges == 6");
    check(g.total_misclassified == 22, "conservation: total_misclassified == 22");
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 1, "conservation: 正常图守恒检验为 1");
    check(g.vertex_correct[0] == 50 && g.vertex_correct[4] == 10,
          "conservation: vertex_correct 取自对角线");

    g.total_misclassified += 1;
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 0, "conservation: 篡改 total_misclassified 后被检出");
    g.total_misclassified -= 1;
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 1, "conservation: 恢复后检验重新通过");

    cm[0][2] = 99; /* 矩阵与图不一致也要检出 */
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 0, "conservation: 矩阵格与边权不一致被检出");
    cm[0][2] = 7;

    cg_free(&g);
    check(g.adj[0] == NULL && g.num_edges == 0, "conservation: cg_free 后清零");
}

/* 2. BFS 可达跳数：直接误判 hop=1、间接可达 hop=2、不可达 hop=-1，parent 链可回溯。 */
static void test_bfs_hops(void)
{
    int cm[NUM_CLASSES][NUM_CLASSES];
    cm_zero(cm);
    cm[0][0] = 10;
    cm[1][1] = 10;
    cm[2][2] = 10;
    cm[3][3] = 10;
    cm[4][4] = 10;
    cm[0][2] = 3;
    cm[2][4] = 1;

    ConfusionGraph g;
    memset(&g, 0, sizeof(g));
    check(cg_build_from_cm(&g, CG_AS_CM(cm)) == 0, "bfs: build 返回 0");
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 1, "bfs: 守恒检验通过");

    int hop[NUM_CLASSES], parent[NUM_CLASSES];
    cg_bfs_reachability(&g, 0, hop, parent);
    check(hop[0] == 0, "bfs: 起点自身 hop[0] == 0");
    check(hop[2] == 1, "bfs: 直接误判 0->2 hop[2] == 1");
    check(hop[4] == 2, "bfs: 间接可达 0->2->4 hop[4] == 2");
    check(hop[1] == -1 && hop[3] == -1, "bfs: 不可达顶点 hop == -1");
    check(parent[4] == 2 && parent[2] == 0 && parent[0] == -1,
          "bfs: parent 链 4 <- 2 <- 0");

    cg_free(&g);
}

/* 3. 有环防死循环与互混识别：0<->2 双向边。 */
static void test_cycle_and_mutual(void)
{
    int cm[NUM_CLASSES][NUM_CLASSES];
    cm_zero(cm);
    cm[0][0] = 5;
    cm[2][2] = 5;
    cm[0][2] = 2;
    cm[2][0] = 1;

    ConfusionGraph g;
    memset(&g, 0, sizeof(g));
    check(cg_build_from_cm(&g, CG_AS_CM(cm)) == 0, "cycle: build 返回 0");
    check(g.num_edges == 2 && g.total_misclassified == 3, "cycle: 双向边 2 条 总权 3");

    int hop[NUM_CLASSES], parent[NUM_CLASSES];
    cg_bfs_reachability(&g, 0, hop, parent);
    check(hop[0] == 0 && hop[2] == 1, "cycle: BFS 遇环正常结束 hop[0]==0 hop[2]==1");
    cg_bfs_reachability(&g, 2, hop, parent);
    check(hop[2] == 0 && hop[0] == 1, "cycle: 从 2 出发 BFS 也能正常结束");

    FILE *tmp = tmpfile();
    check(tmp != NULL, "cycle: tmpfile 创建成功");
    if (tmp != NULL) {
        cg_print_mutual_pairs(&g, tmp);
        cg_dfs_all_paths(&g, 0, 2, tmp);
        check(fflush(tmp) == 0, "cycle: 输出刷新成功");
        rewind(tmp);
        char buf[4096];
        size_t got = fread(buf, 1, sizeof(buf) - 1, tmp);
        buf[got] = '\0';
        check(strstr(buf, "0 <-> 2") != NULL, "cycle: 互混对打印包含 0 <-> 2");
        check(strstr(buf, "mutual confusion pairs: 1") != NULL, "cycle: 互混对总数 == 1");
        check(strstr(buf, "0 -> 2") != NULL, "cycle: DFS 输出简单路径 0 -> 2");
        check(strstr(buf, "total simple paths: 1") != NULL, "cycle: DFS 枚举简单路径不陷入环");
        fclose(tmp);
    }

    cg_free(&g);
}

/* 4. 全对角零误分空图：无边、总误分 0、守恒成立、各遍历安全返回。 */
static void test_empty_graph(void)
{
    int cm[NUM_CLASSES][NUM_CLASSES];
    cm_zero(cm);
    for (int i = 0; i < NUM_CLASSES; ++i) {
        cm[i][i] = 10 + i;
    }

    ConfusionGraph g;
    memset(&g, 0, sizeof(g));
    check(cg_build_from_cm(&g, CG_AS_CM(cm)) == 0, "empty: build 返回 0");
    check(g.num_edges == 0 && g.total_misclassified == 0, "empty: 无边且总误分 0");
    check(cg_verify_conservation(&g, CG_AS_CM(cm)) == 1, "empty: 守恒检验通过");

    int hop[NUM_CLASSES], parent[NUM_CLASSES];
    for (int src = 0; src < NUM_CLASSES; ++src) {
        cg_bfs_reachability(&g, src, hop, parent);
        int ok = hop[src] == 0;
        for (int v = 0; v < NUM_CLASSES; ++v) {
            if (v != src && hop[v] != -1) {
                ok = 0;
            }
        }
        check(ok, "empty: 空图 BFS 仅起点可达其余 -1");
    }

    FILE *tmp = tmpfile();
    check(tmp != NULL, "empty: tmpfile 创建成功");
    if (tmp != NULL) {
        cg_print_top_edges(&g, 5, tmp);
        cg_print_mutual_pairs(&g, tmp);
        cg_dfs_all_paths(&g, 0, 3, tmp);
        cg_dfs_all_paths(&g, 0, 0, tmp);
        check(fflush(tmp) == 0, "empty: 输出刷新成功");
        rewind(tmp);
        char buf[4096];
        size_t got = fread(buf, 1, sizeof(buf) - 1, tmp);
        buf[got] = '\0';
        check(strstr(buf, "no mutual confusion pairs") != NULL, "empty: 无互混对提示");
        check(strstr(buf, "total simple paths: 0") != NULL, "empty: 无路径枚举 0 条");
        fclose(tmp);
    }

    cg_free(&g);
}

int main(void)
{
    printf("==== ★ConfusionGraph 单元测试 ====\n");
    test_conservation();
    test_bfs_hops();
    test_cycle_and_mutual();
    test_empty_graph();
    printf("==== ConfusionGraph summary: %d passed, %d failed ====\n", g_pass, g_fail);
    return g_fail == 0 ? 0 : 1;
}
