#ifndef ROSE_CONFUSION_GRAPH_H
#define ROSE_CONFUSION_GRAPH_H

#include <stdio.h>

#include "common.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * ★ 有向带权混淆图（ConfusionGraph）：选题三方案三的加分数据结构。
 *
 * 顶点：5 个类别 0..4。
 * 边  ：u -> v (u != v) 存在当且仅当混淆矩阵 cm[u][v] > 0，边权为误分张数 cm[u][v]。
 *       对角线 cm[u][u] 不入图，单独记在 vertex_correct[u]。
 * 性质：边数 E <= 5*4 = 20；total_misclassified = 所有边权之和 = 非对角格之和。
 *
 * 使用纪律：调用者传入一个可写的 ConfusionGraph 指针，cg_build_from_cm 会把整个
 * 结构体清空并从零建边（不会去 free 旧边），因此不要对已经建有边的 g 不 free 就
 * 重复 build；正常用法是栈上 memset 后 build 一次，用完 cg_free。
 */

typedef struct GraphEdge {
    int to;
    int weight;
    struct GraphEdge *next;
} GraphEdge;

typedef struct {
    GraphEdge *adj[NUM_CLASSES];
    int vertex_correct[NUM_CLASSES];
    int out_degree[NUM_CLASSES], in_degree[NUM_CLASSES];
    int out_weight[NUM_CLASSES], in_weight[NUM_CLASSES];
    int num_edges;            /* E <= 20 */
    int total_misclassified;  /* 所有边权之和 */
} ConfusionGraph;

/* 从 5x5 混淆矩阵建图（u!=v 且 cm[u][v]>0 时在 adj[u] 尾插边）。成功返回 0，参数非法或内存不足返回 -1。 */
int cg_build_from_cm(ConfusionGraph *g, const int cm[NUM_CLASSES][NUM_CLASSES]);
void cg_free(ConfusionGraph *g);
void cg_print_adj(const ConfusionGraph *g);

/* 边权守恒检验：返回 1 通过、0 不通过（NULL 参数返回 0）。 */
int cg_verify_conservation(const ConfusionGraph *g, const int cm[NUM_CLASSES][NUM_CLASSES]);

/* 从 src 出发的 BFS：dist_hop=-1 不可达、0 为起点、1 为直接误判、>=2 为间接可达。 */
void cg_bfs_reachability(const ConfusionGraph *g, int src, int dist_hop[NUM_CLASSES], int parent[NUM_CLASSES]);

/* 枚举 src 到 dst 的全部简单路径（不重复经过顶点，防环死循环）并打印；src==dst 时输出单点路径。 */
void cg_dfs_all_paths(const ConfusionGraph *g, int src, int dst, FILE *out);

/* 按边权从大到小打印前 top_m 条边（权相同按 from 升序、to 升序）。out 为 NULL 时用 stdout。 */
void cg_print_top_edges(const ConfusionGraph *g, int top_m, FILE *out);

/* 打印互为误判的双向边 u<->v（只枚举 u<v），最后打印互混对总数。 */
void cg_print_mutual_pairs(const ConfusionGraph *g, FILE *out);

#ifdef __cplusplus
}
#endif

/* C11 下把 int[5][5] 传给 const int (*)[5] 形参需要显式转换，避免 -Wpedantic 告警 */
#define CG_AS_CM(m) ((const int (*)[NUM_CLASSES])(m))

#endif /* ROSE_CONFUSION_GRAPH_H */
