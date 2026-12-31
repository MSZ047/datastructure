/*
 * confusion_graph.c —— ★ 有向带权混淆图（ConfusionGraph）实现
 *
 * 纯 C11，仅依赖 stdio/stdlib/string；V = NUM_CLASSES = 5 为编译期常数，
 * 不使用 VLA。图的规模很小（最多 20 条边），所有遍历都在栈上定长数组完成。
 */
#include "confusion_graph.h"

#include <stdlib.h>
#include <string.h>

typedef struct {
    int from;
    int to;
    int weight;
} CgEdgeRec;

static GraphEdge *cg_find_edge(const ConfusionGraph *g, int from, int to)
{
    if (g == NULL || from < 0 || from >= NUM_CLASSES) {
        return NULL;
    }
    for (GraphEdge *e = g->adj[from]; e != NULL; e = e->next) {
        if (e->to == to) {
            return e;
        }
    }
    return NULL;
}

int cg_build_from_cm(ConfusionGraph *g, const int cm[NUM_CLASSES][NUM_CLASSES])
{
    if (g == NULL || cm == NULL) {
        return -1;
    }
    /* 约定：本函数直接清空并初始化 g（不 free 旧边），调用者不要对已有边的图重复 build。 */
    memset(g, 0, sizeof(*g));

    for (int u = 0; u < NUM_CLASSES; ++u) {
        for (int v = 0; v < NUM_CLASSES; ++v) {
            if (u == v) {
                g->vertex_correct[u] += cm[u][u];
                continue;
            }
            int w = cm[u][v];
            if (w <= 0) {
                continue;
            }
            GraphEdge *node = (GraphEdge *)malloc(sizeof(*node));
            if (node == NULL) {
                cg_free(g);
                return -1;
            }
            node->to = v;
            node->weight = w;
            node->next = NULL;
            /* 尾插：保持邻接链按 v 升序，便于阅读与确定性输出。 */
            GraphEdge **link = &g->adj[u];
            while (*link != NULL) {
                link = &(*link)->next;
            }
            *link = node;
            g->out_degree[u]++;
            g->in_degree[v]++;
            g->out_weight[u] += w;
            g->in_weight[v] += w;
            g->num_edges++;
            g->total_misclassified += w;
        }
    }
    return 0;
}

void cg_free(ConfusionGraph *g)
{
    if (g == NULL) {
        return;
    }
    for (int i = 0; i < NUM_CLASSES; ++i) {
        GraphEdge *e = g->adj[i];
        while (e != NULL) {
            GraphEdge *next = e->next;
            free(e);
            e = next;
        }
    }
    memset(g, 0, sizeof(*g));
}

void cg_print_adj(const ConfusionGraph *g)
{
    if (g == NULL) {
        return;
    }
    printf("ConfusionGraph: edges=%d total_misclassified=%d\n",
           g->num_edges, g->total_misclassified);
    for (int u = 0; u < NUM_CLASSES; ++u) {
        printf("  v%d: correct=%d out_deg=%d in_deg=%d out_w=%d in_w=%d | ",
               u, g->vertex_correct[u],
               g->out_degree[u], g->in_degree[u],
               g->out_weight[u], g->in_weight[u]);
        for (const GraphEdge *e = g->adj[u]; e != NULL; e = e->next) {
            printf("%d -> %d (w=%d)", u, e->to, e->weight);
            if (e->next != NULL) {
                printf(", ");
            }
        }
        if (g->adj[u] == NULL) {
            printf("(no outgoing edges)");
        }
        printf("\n");
    }
}

int cg_verify_conservation(const ConfusionGraph *g, const int cm[NUM_CLASSES][NUM_CLASSES])
{
    if (g == NULL || cm == NULL) {
        return 0;
    }

    /* ① 边权总和 == 全部误分格之和 */
    int non_diag = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        for (int v = 0; v < NUM_CLASSES; ++v) {
            if (u != v) {
                non_diag += cm[u][v];
            }
        }
    }
    if (g->total_misclassified != non_diag) {
        return 0;
    }

    /* ② 出权/入权总和 == 总误分 */
    int out_sum = 0, in_sum = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        out_sum += g->out_weight[u];
        in_sum += g->in_weight[u];
    }
    if (out_sum != g->total_misclassified || in_sum != g->total_misclassified) {
        return 0;
    }

    /* ③ 逐顶点核对邻接表与矩阵一致，且无自环 */
    int calc_in_deg[NUM_CLASSES] = {0, 0, 0, 0, 0};
    int calc_in_w[NUM_CLASSES] = {0, 0, 0, 0, 0};
    int edge_total = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        if (g->vertex_correct[u] != cm[u][u]) {
            return 0;
        }
        int deg = 0;
        int wsum = 0;
        for (const GraphEdge *e = g->adj[u]; e != NULL; e = e->next) {
            if (e->to < 0 || e->to >= NUM_CLASSES || e->to == u) {
                return 0; /* 自环或非法顶点 */
            }
            if (e->weight <= 0) {
                return 0;
            }
            deg++;
            wsum += e->weight;
            edge_total++;
            calc_in_deg[e->to]++;
            calc_in_w[e->to] += e->weight;
        }
        if (deg != g->out_degree[u] || wsum != g->out_weight[u]) {
            return 0;
        }
        for (int v = 0; v < NUM_CLASSES; ++v) {
            if (v == u) {
                continue;
            }
            const GraphEdge *e = cg_find_edge(g, u, v);
            int got = e != NULL ? e->weight : 0;
            int want = cm[u][v] > 0 ? cm[u][v] : 0;
            if (got != want) {
                return 0;
            }
        }
    }
    for (int v = 0; v < NUM_CLASSES; ++v) {
        if (g->in_degree[v] != calc_in_deg[v] || g->in_weight[v] != calc_in_w[v]) {
            return 0;
        }
    }
    if (g->num_edges != edge_total) {
        return 0;
    }
    return 1;
}

void cg_bfs_reachability(const ConfusionGraph *g, int src,
                         int dist_hop[NUM_CLASSES], int parent[NUM_CLASSES])
{
    if (dist_hop == NULL || parent == NULL) {
        return;
    }
    for (int i = 0; i < NUM_CLASSES; ++i) {
        dist_hop[i] = -1;
        parent[i] = -1;
    }
    if (g == NULL || src < 0 || src >= NUM_CLASSES) {
        return;
    }

    int queue[NUM_CLASSES];
    int head = 0, tail = 0;
    dist_hop[src] = 0;
    queue[tail++] = src;
    while (head < tail) {
        int u = queue[head++];
        for (const GraphEdge *e = g->adj[u]; e != NULL; e = e->next) {
            int v = e->to;
            if (v < 0 || v >= NUM_CLASSES) {
                continue;
            }
            if (dist_hop[v] == -1) {
                dist_hop[v] = dist_hop[u] + 1;
                parent[v] = u;
                if (tail < NUM_CLASSES) {
                    queue[tail++] = v;
                }
            }
        }
    }
}

static void cg_dfs_rec(const ConfusionGraph *g, int cur, int dst,
                       int visited[NUM_CLASSES], int path[NUM_CLASSES],
                       int depth, FILE *out, int *count)
{
    if (depth >= NUM_CLASSES) {
        return; /* 防御：简单路径最多经过 NUM_CLASSES 个顶点 */
    }
    if (cur == dst) {
        for (int i = 0; i < depth; ++i) {
            fprintf(out, "%s%d", i > 0 ? " -> " : "", path[i]);
        }
        fprintf(out, "\n");
        (*count)++;
        return;
    }
    for (const GraphEdge *e = g->adj[cur]; e != NULL; e = e->next) {
        int v = e->to;
        if (v < 0 || v >= NUM_CLASSES || visited[v]) {
            continue;
        }
        visited[v] = 1;
        path[depth] = v;
        cg_dfs_rec(g, v, dst, visited, path, depth + 1, out, count);
        visited[v] = 0;
    }
}

void cg_dfs_all_paths(const ConfusionGraph *g, int src, int dst, FILE *out)
{
    if (g == NULL || out == NULL) {
        return;
    }
    if (src < 0 || src >= NUM_CLASSES || dst < 0 || dst >= NUM_CLASSES) {
        return;
    }
    int visited[NUM_CLASSES] = {0, 0, 0, 0, 0};
    int path[NUM_CLASSES] = {0, 0, 0, 0, 0};
    int count = 0;
    visited[src] = 1;
    path[0] = src;
    cg_dfs_rec(g, src, dst, visited, path, 1, out, &count);
    fprintf(out, "total simple paths: %d\n", count);
}

void cg_print_top_edges(const ConfusionGraph *g, int top_m, FILE *out)
{
    if (g == NULL) {
        return;
    }
    if (out == NULL) {
        out = stdout;
    }
    CgEdgeRec edges[NUM_CLASSES * (NUM_CLASSES - 1)];
    int n = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        for (const GraphEdge *e = g->adj[u]; e != NULL; e = e->next) {
            if (n >= NUM_CLASSES * (NUM_CLASSES - 1)) {
                break;
            }
            edges[n].from = u;
            edges[n].to = e->to;
            edges[n].weight = e->weight;
            n++;
        }
    }
    /* 插入排序：权降序；权相同按 from 升序、to 升序，保证确定性输出。 */
    for (int i = 1; i < n; ++i) {
        CgEdgeRec key = edges[i];
        int j = i - 1;
        while (j >= 0) {
            const CgEdgeRec *c = &edges[j];
            int before = 0;
            if (key.weight != c->weight) {
                before = key.weight > c->weight;
            } else if (key.from != c->from) {
                before = key.from < c->from;
            } else {
                before = key.to < c->to;
            }
            if (!before) {
                break;
            }
            edges[j + 1] = edges[j];
            --j;
        }
        edges[j + 1] = key;
    }
    int limit = top_m < 0 ? 0 : top_m;
    if (limit > n) {
        limit = n;
    }
    for (int i = 0; i < limit; ++i) {
        fprintf(out, "%d. %d -> %d  weight=%d\n",
                i + 1, edges[i].from, edges[i].to, edges[i].weight);
    }
}

void cg_print_mutual_pairs(const ConfusionGraph *g, FILE *out)
{
    if (g == NULL) {
        return;
    }
    if (out == NULL) {
        out = stdout;
    }
    int mutual = 0;
    for (int u = 0; u < NUM_CLASSES; ++u) {
        for (int v = u + 1; v < NUM_CLASSES; ++v) {
            const GraphEdge *uv = cg_find_edge(g, u, v);
            const GraphEdge *vu = cg_find_edge(g, v, u);
            if (uv != NULL && vu != NULL) {
                fprintf(out, "%d <-> %d (w_uv=%d, w_vu=%d)\n",
                        u, v, uv->weight, vu->weight);
                mutual++;
            }
        }
    }
    fprintf(out, "mutual confusion pairs: %d\n", mutual);
    if (mutual == 0) {
        fprintf(out, "no mutual confusion pairs\n");
    }
}
