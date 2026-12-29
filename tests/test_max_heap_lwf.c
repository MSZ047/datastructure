#include <math.h>
#include <stdio.h>
#include <string.h>

#include "max_heap.h"

static int failures = 0;

#define CHECK(cond, msg) do { \
    if (!(cond)) { \
        fprintf(stderr, "FAIL line %d: %s\n", __LINE__, (msg)); \
        failures++; \
    } \
} while (0)

static NeighborItem make_item(const char *id, double dist, int label) {
    NeighborItem item;
    memset(&item, 0, sizeof(item));
    (void)snprintf(item.sample_id, sizeof(item.sample_id), "%s", id);
    item.dist = dist;
    item.label_id = label;
    return item;
}

static void expect_sorted(const MaxHeap *h, const char *const *ids, size_t n) {
    NeighborItem out[16];
    size_t out_n = 0;
    OpsCounter ops;
    size_t i;

    ops_counter_reset(&ops);
    heap_export_sorted(h, out, &out_n, &ops);
    CHECK(out_n == n, "exported neighbour count");
    for (i = 0; i < n && i < out_n; i++) {
        CHECK(strcmp(out[i].sample_id, ids[i]) == 0, "neighbour order");
    }
}

static void expect_heap_ids(const MaxHeap *h, const char *const *ids, size_t n,
                            const char *what) {
    size_t i;

    CHECK(h->size == n, what);
    for (i = 0; i < n && i < h->size; ++i) {
        CHECK(strcmp(h->data[i].sample_id, ids[i]) == 0, what);
    }
}

static size_t read_trace(FILE *fp, char *buf, size_t cap) {
    size_t n;

    (void)fflush(fp);
    rewind(fp);
    n = fread(buf, 1, cap - 1, fp);
    buf[n] = '\0';
    return n;
}

static int count_substr(const char *haystack, const char *needle) {
    int count = 0;
    const char *p = haystack;

    while ((p = strstr(p, needle)) != NULL) {
        count++;
        p++;
    }
    return count;
}

/*
 * B-1 regression: the comparator is the exact (double dist, sample_id) total
 * order. DIST_EPS is not used for neighbour ranking. In particular
 * Z@0.0, M@4e-13, A@1.3e-12 must not form the old EPS cycle.
 */
static void test_comparator(void) {
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem a1 = make_item("A", 1.0, 0);
    NeighborItem b1 = make_item("B", 1.0, 1);
    NeighborItem c_near = make_item("C", 1.0 + 5e-13, 0);
    NeighborItem z_near = make_item("Z", 1.0, 0);
    NeighborItem a_near = make_item("A", 1.0 + 5e-13, 0);
    NeighborItem far = make_item("A", 1.0 + 2e-12, 0);
    NeighborItem z0 = make_item("Z", 0.0, 0);
    NeighborItem m0 = make_item("M", 4e-13, 0);
    NeighborItem a0 = make_item("A", 1.3e-12, 0);
    OpsCounter ops;

    ops_counter_reset(&ops);
    CHECK(neighbor_is_better(&b, &a, &ops) == 1, "smaller distance wins");
    CHECK(neighbor_is_better(&a, &b, &ops) == 0, "larger distance loses");
    CHECK(neighbor_is_better(&a1, &b1, &ops) == 1,
          "exactly equal distance: smaller id wins");
    CHECK(neighbor_is_better(&b1, &a1, &ops) == 0,
          "exactly equal distance: larger id loses");
    CHECK(neighbor_is_better(&z_near, &a_near, &ops) == 1,
          "smaller distance by 5e-13 wins even with the larger id (old EPS band)");
    CHECK(neighbor_is_better(&a_near, &z_near, &ops) == 0,
          "larger distance loses inside the old EPS band even with the smaller id");
    CHECK(neighbor_is_better(&a1, &c_near, &ops) == 1,
          "smaller distance wins when distance and id agree");
    CHECK(neighbor_is_better(&c_near, &a1, &ops) == 0,
          "reverse near-distance comparison is false");
    CHECK(neighbor_is_better(&a1, &far, &ops) == 1,
          "distance difference beyond the old EPS still uses distance");
    CHECK(neighbor_is_better(&z0, &a0, &ops) == 1,
          "B-1 ring: Z@0 is better than A@1.3e-12");
    CHECK(neighbor_is_better(&a0, &m0, &ops) == 0,
          "B-1 ring: A@1.3e-12 is not better than M@4e-13");
    CHECK(neighbor_is_better(&m0, &z0, &ops) == 0,
          "B-1 ring: M@4e-13 is not better than Z@0");
    CHECK(neighbor_is_better(&a0, &z0, &ops) == 0,
          "B-1 ring is acyclic: A is not better than Z");
    CHECK(neighbor_is_better(&m0, &a0, &ops) == 1,
          "B-1 ring: M is better than A");
    CHECK(neighbor_is_better(&z0, &m0, &ops) == 1,
          "B-1 ring: Z is better than M");
    CHECK(neighbor_is_better(&z0, &z0, &ops) == 0,
          "comparator is irreflexive on identical keys");
    CHECK(ops.comparisons == 16, "one comparison per neighbour_is_better call");
    CHECK(ops.dist_calcs == 0, "comparator does not calculate distances");
}

static void test_taskbook_ae_k3(void) {
    MaxHeap h;
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem c = make_item("C", 1.0, 3);
    NeighborItem d = make_item("D", 1.0, 1);
    NeighborItem e = make_item("E", 2.0, 0);
    OpsCounter ops;
    const char *const after_c[] = {"C", "B", "A"};
    const char *const after_d[] = {"C", "D", "B"};
    const char *const after_e[] = {"C", "D", "B"};

    ops_counter_reset(&ops);
    CHECK(heap_init(&h, 3) == 0, "init K=3 heap");
    CHECK(heap_push_or_replace(&h, &a, &ops) == 1, "push A");
    CHECK(heap_push_or_replace(&h, &b, &ops) == 1, "push B");
    CHECK(heap_push_or_replace(&h, &c, &ops) == 1, "push C");
    expect_sorted(&h, after_c, 3);
    CHECK(heap_push_or_replace(&h, &d, &ops) == 1, "replace root with D");
    CHECK(h.size == 3, "heap remains full after D");
    CHECK(strcmp(h.data[0].sample_id, "B") == 0, "D sifts down below B");
    CHECK(strcmp(h.data[1].sample_id, "D") == 0, "D ends at index 1");
    CHECK(strcmp(h.data[2].sample_id, "C") == 0, "C stays at index 2");
    expect_sorted(&h, after_d, 3);
    CHECK(heap_push_or_replace(&h, &e, &ops) == 0, "E ties B but has larger id");
    CHECK(h.size == 3, "heap unchanged after discarding E");
    expect_sorted(&h, after_e, 3);
    CHECK(ops.comparisons > 0, "heap comparisons counted");
    CHECK(ops.swaps_or_moves > 0, "heap moves counted");
    CHECK(ops.dist_calcs == 0, "heap uses precomputed distances");
    heap_free(&h);
    CHECK(h.data == NULL && h.size == 0 && h.capacity == 0, "heap_free resets fields");
}

static void test_taskbook_ae_variant(void) {
    MaxHeap h;
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem c = make_item("C", 1.0, 3);
    NeighborItem d = make_item("D", 1.0, 1);
    NeighborItem e = make_item("E", 1.5, 0);
    const char *const expected[] = {"C", "D", "E"};
    OpsCounter ops;

    ops_counter_reset(&ops);
    CHECK(heap_init(&h, 3) == 0, "init K=3 heap");
    CHECK(heap_push_or_replace(&h, &a, &ops) == 1, "push A");
    CHECK(heap_push_or_replace(&h, &b, &ops) == 1, "push B");
    CHECK(heap_push_or_replace(&h, &c, &ops) == 1, "push C");
    CHECK(heap_push_or_replace(&h, &d, &ops) == 1, "push D");
    CHECK(heap_push_or_replace(&h, &e, &ops) == 1, "E at 1.5 replaces B");
    CHECK(strcmp(h.data[0].sample_id, "E") == 0, "E remains root as worst");
    CHECK(strcmp(h.data[1].sample_id, "D") == 0, "D is worse child of E");
    CHECK(strcmp(h.data[2].sample_id, "C") == 0, "C stays at index 2");
    expect_sorted(&h, expected, 3);
    heap_free(&h);
}

static void test_k1_and_underfilled(void) {
    MaxHeap h;
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem c = make_item("C", 1.0, 3);
    NeighborItem d = make_item("D", 1.0, 1);
    NeighborItem e = make_item("E", 2.0, 0);
    const char *const expected_k1[] = {"C"};
    const char *const expected_all[] = {"C", "D", "B", "E", "A"};
    const char *const expected_underfilled[] = {"C", "B", "A"};
    NeighborItem out[5];
    NeighborItem out2[5];
    size_t out_n = 0;
    size_t out_n2 = 0;
    OpsCounter ops;

    ops_counter_reset(&ops);
    CHECK(heap_init(&h, 1) == 0, "init K=1 heap");
    CHECK(heap_push_or_replace(&h, &a, &ops) == 1, "push A K=1");
    CHECK(heap_push_or_replace(&h, &b, &ops) == 1, "replace with B");
    CHECK(heap_push_or_replace(&h, &c, &ops) == 1, "replace with C");
    CHECK(heap_push_or_replace(&h, &d, &ops) == 0, "D loses tie to C");
    CHECK(heap_push_or_replace(&h, &e, &ops) == 0, "E loses to C");
    expect_sorted(&h, expected_k1, 1);
    heap_free(&h);

    CHECK(heap_init(&h, 5) == 0, "init K=5 heap");
    CHECK(heap_push_or_replace(&h, &a, &ops) == 1, "push A K=5");
    CHECK(heap_push_or_replace(&h, &b, &ops) == 1, "push B K=5");
    CHECK(heap_push_or_replace(&h, &c, &ops) == 1, "push C K=5");
    CHECK(heap_push_or_replace(&h, &d, &ops) == 1, "push D K=5");
    CHECK(heap_push_or_replace(&h, &e, &ops) == 1, "push E K=5");
    CHECK(h.size == 5, "K=n_train keeps all five items");
    expect_sorted(&h, expected_all, 5);
    heap_clear(&h);
    CHECK(h.size == 0 && h.capacity == 5, "clear keeps capacity");
    CHECK(heap_push_or_replace(&h, &a, &ops) == 1, "reuse cleared heap");
    CHECK(heap_push_or_replace(&h, &b, &ops) == 1, "push B after clear");
    CHECK(heap_push_or_replace(&h, &c, &ops) == 1, "push C after clear");
    expect_sorted(&h, expected_underfilled, 3);

    /* Exporting must not change the heap or its order. */
    ops_counter_reset(&ops);
    heap_export_sorted(&h, out, &out_n, &ops);
    heap_export_sorted(&h, out2, &out_n2, &ops);
    CHECK(out_n == 3, "export size");
    CHECK(out_n2 == 3, "second export size");
    CHECK(h.size == 3 && strcmp(h.data[0].sample_id, "A") == 0,
          "export leaves heap unchanged");
    for (size_t i = 0; i < 3; i++) {
        CHECK(strcmp(out[i].sample_id, out2[i].sample_id) == 0,
              "repeated export keeps neighbour order");
        CHECK(fabs(out[i].dist - out2[i].dist) < 1e-15,
              "repeated export keeps distance");
    }
    heap_free(&h);
}

static void test_invalid_arguments(void) {
    MaxHeap h;
    NeighborItem item = make_item("A", 1.0, 0);
    NeighborItem out[1];
    size_t out_n = 99;

    CHECK(heap_init(NULL, 3) == -1, "reject null heap");
    CHECK(heap_init(&h, 0) == -1, "reject zero capacity");
    CHECK(h.data == NULL && h.size == 0, "failed init leaves empty heap");
    CHECK(heap_init(&h, 1) == 0, "init valid heap");
    CHECK(heap_push_or_replace(NULL, &item, NULL) == -1, "reject null heap push");
    CHECK(heap_push_or_replace(&h, NULL, NULL) == -1, "reject null item push");
    CHECK(heap_push_or_replace_traced(NULL, &item, NULL, NULL) == -1,
          "traced push rejects null heap");
    CHECK(heap_push_or_replace_traced(&h, NULL, NULL, NULL) == -1,
          "traced push rejects null item");
    heap_export_sorted(&h, out, &out_n, NULL);
    CHECK(out_n == 0, "empty heap exports zero items");
    heap_export_sorted(NULL, out, &out_n, NULL);
    CHECK(out_n == 0, "null heap exports zero items");
    heap_free(&h);
    heap_free(NULL);
    heap_clear(NULL);
}

/*
 * Golden operation counts from the frozen A-E reference (x86-64 NeighborItem
 * is 40 bytes; max_heap itself never sets extra_bytes or dist_calcs).
 * K=5 covers the K>n_train case used by KNN (capacity is min(K, n_train)).
 */
static void test_ae_golden_ops(void) {
    typedef struct {
        double e_dist;
        size_t k;
        unsigned long long comparisons;
        unsigned long long moves;
    } Golden;
    const Golden cases[] = {
        {2.0, 3, 7, 11},
        {2.0, 1, 4, 4},
        {1.5, 3, 9, 12},
        {1.5, 1, 4, 4},
        {2.0, 5, 11, 18}
    };
    size_t ci;

    for (ci = 0; ci < sizeof cases / sizeof cases[0]; ++ci) {
        NeighborItem items[5];
        MaxHeap h;
        NeighborItem out[8];
        size_t out_n = 0;
        OpsCounter ops;
        size_t i;

        items[0] = make_item("A", 4.0, 0);
        items[1] = make_item("B", 2.0, 1);
        items[2] = make_item("C", 1.0, 3);
        items[3] = make_item("D", 1.0, 1);
        items[4] = make_item("E", cases[ci].e_dist, 0);
        ops_counter_reset(&ops);
        CHECK(heap_init(&h, cases[ci].k) == 0, "golden: heap init");
        for (i = 0; i < 5; ++i) {
            (void)heap_push_or_replace(&h, &items[i], &ops);
        }
        heap_export_sorted(&h, out, &out_n, &ops);
        CHECK(out_n == cases[ci].k, "golden: exported count");
        CHECK((unsigned long long)ops.comparisons == cases[ci].comparisons,
              "golden: comparisons A-E");
        CHECK((unsigned long long)ops.swaps_or_moves == cases[ci].moves,
              "golden: swaps_or_moves A-E");
        CHECK(ops.dist_calcs == 0, "golden: pure heap does not calculate distances");
        CHECK(ops.extra_bytes == 0, "golden: max_heap does not set extra_bytes");
        heap_free(&h);
    }
}

/* B-1 regression: all six input orders give Z then M (K=2) and Z (K=1). */
static void test_ring_heap_orders(void) {
    const char *const names[3] = {"Z", "M", "A"};
    const double dists[3] = {0.0, 4e-13, 1.3e-12};
    const int perms[6][3] = {
        {0, 1, 2}, {0, 2, 1}, {1, 0, 2},
        {1, 2, 0}, {2, 0, 1}, {2, 1, 0}
    };
    size_t p;

    for (p = 0; p < 6; ++p) {
        size_t k;
        for (k = 1; k <= 2; ++k) {
            MaxHeap h;
            NeighborItem out[2];
            size_t out_n = 0;
            OpsCounter ops;
            size_t i;

            ops_counter_reset(&ops);
            CHECK(heap_init(&h, k) == 0, "ring: heap init");
            for (i = 0; i < 3; ++i) {
                int idx = perms[p][i];
                NeighborItem item = make_item(names[idx], dists[idx], idx);
                (void)heap_push_or_replace(&h, &item, &ops);
            }
            heap_export_sorted(&h, out, &out_n, &ops);
            CHECK(out_n == k, "ring: exported count");
            CHECK(strcmp(out[0].sample_id, "Z") == 0,
                  "ring: Z is nearest for every input order");
            if (k == 2) {
                CHECK(strcmp(out[1].sample_id, "M") == 0,
                      "ring: M is second for every input order");
            }
            heap_free(&h);
        }
    }
}

static void test_heap_push_traced(void) {
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem c = make_item("C", 1.0, 3);
    NeighborItem d = make_item("D", 1.0, 1);
    NeighborItem e2 = make_item("E", 2.0, 0);
    NeighborItem e15 = make_item("E", 1.5, 0);
    OpsCounter plain_ops;
    OpsCounter traced_ops;
    MaxHeap h1;
    MaxHeap h2;
    NeighborItem out1[3];
    NeighborItem out2[3];
    size_t n1 = 0;
    size_t n2 = 0;
    char buf[8192];
    FILE *tf;
    size_t i;

    /* traced(NULL) must behave exactly like heap_push_or_replace(). */
    ops_counter_reset(&plain_ops);
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 3) == 0 && heap_init(&h2, 3) == 0,
          "traced parity: init heaps");
    {
        const NeighborItem *seq[5] = {&a, &b, &c, &d, &e2};

        for (i = 0; i < 5; ++i) {
            int r1 = heap_push_or_replace(&h1, seq[i], &plain_ops);
            int r2 = heap_push_or_replace_traced(&h2, seq[i], &traced_ops, NULL);
            CHECK(r1 == r2, "traced(NULL) returns the same push result");
        }
    }
    CHECK(plain_ops.comparisons == traced_ops.comparisons &&
          plain_ops.swaps_or_moves == traced_ops.swaps_or_moves &&
          plain_ops.dist_calcs == traced_ops.dist_calcs &&
          plain_ops.extra_bytes == traced_ops.extra_bytes,
          "traced(NULL) updates OpsCounter identically");
    CHECK(h1.size == h2.size, "traced(NULL) keeps the same heap size");
    for (i = 0; i < h1.size; ++i) {
        CHECK(strcmp(h1.data[i].sample_id, h2.data[i].sample_id) == 0 &&
              h1.data[i].dist == h2.data[i].dist,
              "traced(NULL) keeps the same heap array");
    }
    heap_export_sorted(&h1, out1, &n1, &plain_ops);
    heap_export_sorted(&h2, out2, &n2, &traced_ops);
    CHECK(n1 == n2 && n1 == 3, "traced(NULL) export count");
    for (i = 0; i < n1; ++i) {
        CHECK(strcmp(out1[i].sample_id, out2[i].sample_id) == 0,
              "traced(NULL) export order");
    }
    CHECK(plain_ops.comparisons == traced_ops.comparisons &&
          plain_ops.swaps_or_moves == traced_ops.swaps_or_moves,
          "traced(NULL) export updates OpsCounter identically");
    heap_free(&h1);
    heap_free(&h2);

    /* S2: D replaces root A, chooses worse child B, swaps once, then stops. */
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 3) == 0, "traced replace: init heap");
    (void)heap_push_or_replace(&h1, &a, &traced_ops);
    (void)heap_push_or_replace(&h1, &b, &traced_ops);
    (void)heap_push_or_replace(&h1, &c, &traced_ops);
    ops_counter_reset(&traced_ops);
    tf = tmpfile();
    CHECK(tf != NULL, "traced replace: tmpfile available");
    if (tf) {
        CHECK(heap_push_or_replace_traced(&h1, &d, &traced_ops, tf) == 1,
              "traced replace: D replaces the root");
        CHECK(traced_ops.comparisons == 3 && traced_ops.swaps_or_moves == 2,
              "traced replace: D step counts 3 comparisons and 2 moves");
        {
            const char *const ids[3] = {"B", "D", "C"};
            expect_heap_ids(&h1, ids, 3, "traced replace: heap array after D");
        }
        (void)read_trace(tf, buf, sizeof buf);
        CHECK(count_substr(buf, "[HEAP] event=") == 4,
              "D replacement emits four internal events");
        CHECK(strstr(buf, "[HEAP] event=replace_root sample_id=D dist=1 label=1 heap=[D:1,B:2,C:1]")
                      != NULL, "trace records root replacement with post-replace heap");
        CHECK(strstr(buf, "[HEAP] event=choose_worst_child idx=0 left=1(B:2) right=2(C:1) worst=1(B:2)")
                      != NULL, "trace records the worse-child choice B");
        CHECK(strstr(buf, "[HEAP] event=swap idx=0 with=1 sample_id=D dist=1 heap=[B:2,D:1,C:1]")
                      != NULL, "trace records the swap of D and B");
        CHECK(strstr(buf, "[HEAP] event=stop idx=1 reason=no_children heap=[B:2,D:1,C:1]")
                      != NULL, "trace records the leaf stop");
        fclose(tf);
    }

    /* A discard emits no [HEAP] event and still counts its root comparison. */
    tf = tmpfile();
    CHECK(tf != NULL, "traced discard: tmpfile available");
    if (tf) {
        long before = ftell(tf);
        CHECK(heap_push_or_replace_traced(&h1, &e2, &traced_ops, tf) == 0,
              "traced discard: E at 2.0 is discarded");
        (void)fflush(tf);
        CHECK(ftell(tf) == before, "traced discard: no trace output");
        CHECK(traced_ops.comparisons == 4 && traced_ops.swaps_or_moves == 2,
              "traced discard: one root comparison, no move");
        fclose(tf);
    }
    heap_free(&h1);

    /* E=1.5 replaces B but stops at the root: current is worse than worst child D. */
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 3) == 0, "traced no-swap: init heap");
    (void)heap_push_or_replace(&h1, &a, &traced_ops);
    (void)heap_push_or_replace(&h1, &b, &traced_ops);
    (void)heap_push_or_replace(&h1, &c, &traced_ops);
    (void)heap_push_or_replace(&h1, &d, &traced_ops);
    ops_counter_reset(&traced_ops);
    tf = tmpfile();
    CHECK(tf != NULL, "traced no-swap: tmpfile available");
    if (tf) {
        CHECK(heap_push_or_replace_traced(&h1, &e15, &traced_ops, tf) == 1,
              "traced no-swap: E=1.5 replaces the root");
        CHECK(traced_ops.comparisons == 3 && traced_ops.swaps_or_moves == 1,
              "traced no-swap: counts 3 comparisons and 1 move");
        {
            const char *const ids[3] = {"E", "D", "C"};
            expect_heap_ids(&h1, ids, 3, "traced no-swap: heap array after E=1.5");
        }
        (void)read_trace(tf, buf, sizeof buf);
        CHECK(count_substr(buf, "[HEAP] event=") == 3,
              "no-swap replacement emits three internal events");
        CHECK(strstr(buf, "[HEAP] event=replace_root sample_id=E dist=1.5 label=0 heap=[E:1.5,D:1,C:1]")
                      != NULL, "trace records E=1.5 root replacement");
        CHECK(strstr(buf, "[HEAP] event=choose_worst_child idx=0 left=1(D:1) right=2(C:1) worst=1(D:1)")
                      != NULL, "trace records the worst-child choice D");
        CHECK(strstr(buf, "[HEAP] event=stop idx=0 reason=not_better_than_worst heap=[E:1.5,D:1,C:1]")
                      != NULL, "trace records the no-swap stop reason");
        CHECK(strstr(buf, "event=swap") == NULL,
              "no-swap replacement emits no swap event");
        fclose(tf);
    }
    heap_free(&h1);

    /* K=1 replacement: sift_down stops immediately because there are no children. */
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 1) == 0, "traced K=1: init heap");
    (void)heap_push_or_replace(&h1, &a, &traced_ops);
    ops_counter_reset(&traced_ops);
    tf = tmpfile();
    CHECK(tf != NULL, "traced K=1: tmpfile available");
    if (tf) {
        CHECK(heap_push_or_replace_traced(&h1, &b, &traced_ops, tf) == 1,
              "traced K=1: B replaces A");
        CHECK(traced_ops.comparisons == 1 && traced_ops.swaps_or_moves == 1,
              "traced K=1: counts 1 comparison and 1 move");
        {
            const char *const ids[1] = {"B"};
            expect_heap_ids(&h1, ids, 1, "traced K=1: heap array after B");
        }
        (void)read_trace(tf, buf, sizeof buf);
        CHECK(count_substr(buf, "[HEAP] event=") == 2,
              "K=1 replacement emits two internal events");
        CHECK(strstr(buf, "[HEAP] event=replace_root sample_id=B dist=2 label=1 heap=[B:2]")
                      != NULL, "trace records the K=1 root replacement");
        CHECK(strstr(buf, "[HEAP] event=stop idx=0 reason=no_children heap=[B:2]")
                      != NULL, "trace records the no-children stop");
        fclose(tf);
    }
    heap_free(&h1);

    /* Right child is the worse child: input A, C, B then D. */
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 3) == 0, "traced right-child: init heap");
    (void)heap_push_or_replace(&h1, &a, &traced_ops);
    (void)heap_push_or_replace(&h1, &c, &traced_ops);
    (void)heap_push_or_replace(&h1, &b, &traced_ops);
    ops_counter_reset(&traced_ops);
    tf = tmpfile();
    CHECK(tf != NULL, "traced right-child: tmpfile available");
    if (tf) {
        CHECK(heap_push_or_replace_traced(&h1, &d, &traced_ops, tf) == 1,
              "traced right-child: D replaces the root");
        CHECK(traced_ops.comparisons == 3 && traced_ops.swaps_or_moves == 2,
              "traced right-child: counts 3 comparisons and 2 moves");
        {
            const char *const ids[3] = {"B", "C", "D"};
            expect_heap_ids(&h1, ids, 3,
                            "traced right-child: heap array after D");
        }
        (void)read_trace(tf, buf, sizeof buf);
        CHECK(strstr(buf, "[HEAP] event=choose_worst_child idx=0 left=1(C:1) right=2(B:2) worst=2(B:2)")
                      != NULL, "trace records the right child B as worse");
        CHECK(strstr(buf, "[HEAP] event=swap idx=0 with=2 sample_id=D dist=1 heap=[B:2,C:1,D:1]")
                      != NULL, "trace records the swap with the right child");
        fclose(tf);
    }
    heap_free(&h1);

    /* Insert path stays silent even when traced. */
    ops_counter_reset(&traced_ops);
    CHECK(heap_init(&h1, 3) == 0, "traced insert: init heap");
    tf = tmpfile();
    CHECK(tf != NULL, "traced insert: tmpfile available");
    if (tf) {
        long before = ftell(tf);
        CHECK(heap_push_or_replace_traced(&h1, &a, &traced_ops, tf) == 1,
              "traced insert: A is inserted");
        (void)fflush(tf);
        CHECK(ftell(tf) == before, "traced insert: no trace output");
        CHECK(traced_ops.comparisons == 0 && traced_ops.swaps_or_moves == 1,
              "traced insert: no comparisons and one move");
        fclose(tf);
    }
    heap_free(&h1);
}

int main(void) {
    test_comparator();
    test_taskbook_ae_k3();
    test_taskbook_ae_variant();
    test_k1_and_underfilled();
    test_invalid_arguments();
    test_ae_golden_ops();
    test_ring_heap_orders();
    test_heap_push_traced();

    if (failures != 0) {
        fprintf(stderr, "max_heap LWF tests: %d failure(s)\n", failures);
        return 1;
    }
    puts("max_heap LWF tests: all checks passed");
    return 0;
}
