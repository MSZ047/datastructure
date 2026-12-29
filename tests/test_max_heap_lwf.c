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

static void test_comparator(void) {
    NeighborItem a = make_item("A", 4.0, 0);
    NeighborItem b = make_item("B", 2.0, 1);
    NeighborItem a2 = make_item("A", 1.0, 0);
    NeighborItem b2 = make_item("B", 1.0, 1);
    NeighborItem c2 = make_item("C", 1.0 + 5e-13, 0);
    NeighborItem far = make_item("A", 1.0 + 2e-12, 0);
    OpsCounter ops;

    ops_counter_reset(&ops);
    CHECK(neighbor_is_better(&b, &a, &ops) == 1, "smaller distance wins");
    CHECK(neighbor_is_better(&a, &b, &ops) == 0, "larger distance loses");
    CHECK(neighbor_is_better(&a2, &b2, &ops) == 1, "equal distance smaller id wins");
    CHECK(neighbor_is_better(&b2, &a2, &ops) == 0, "equal distance larger id loses");
    CHECK(neighbor_is_better(&a2, &c2, &ops) == 1, "epsilon ties use id");
    CHECK(neighbor_is_better(&a2, &far, &ops) == 1, "difference beyond epsilon uses distance");
    CHECK(ops.comparisons == 6, "one comparison per neighbour_is_better call");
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
    CHECK(h.size == 5, "K>n keeps all five items");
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
    heap_export_sorted(&h, out, &out_n, NULL);
    CHECK(out_n == 0, "empty heap exports zero items");
    heap_export_sorted(NULL, out, &out_n, NULL);
    CHECK(out_n == 0, "null heap exports zero items");
    heap_free(&h);
    heap_free(NULL);
    heap_clear(NULL);
}

int main(void) {
    test_comparator();
    test_taskbook_ae_k3();
    test_taskbook_ae_variant();
    test_k1_and_underfilled();
    test_invalid_arguments();

    if (failures != 0) {
        fprintf(stderr, "max_heap LWF tests: %d failure(s)\n", failures);
        return 1;
    }
    puts("max_heap LWF tests: all checks passed");
    return 0;
}
