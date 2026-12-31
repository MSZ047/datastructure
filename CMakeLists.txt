cmake_minimum_required(VERSION 3.16)
project(rose_engine LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(ENABLE_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)

# Core C11 engine sources (production Line B: src_c/ + rose_engine CLI).
set(ROSE_ENGINE_SOURCES
    src_c/main.c
    src_c/label_map.c
    src_c/confusion_matrix.c
    src_c/test_cm.c
    src_c/cm_from_csv.c
    src_c/max_heap.c
    src_c/knn.c
    src_c/cli_bridge.c
    src_c/test_suite.c
    src_c/engine_bridge.c
    src_c/ds_selftest.c
    src_c/confusion_graph.c
)

add_executable(rose_engine ${ROSE_ENGINE_SOURCES})
target_include_directories(rose_engine PRIVATE src_c)

if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(rose_engine PRIVATE -Wall -Wextra -Wpedantic -Wvla)
    if(ENABLE_SANITIZERS)
        target_compile_options(rose_engine PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
        target_link_options(rose_engine PRIVATE -fsanitize=address,undefined)
    endif()
elseif(MSVC)
    target_compile_options(rose_engine PRIVATE /W4 /utf-8)
    target_compile_definitions(rose_engine PRIVATE _CRT_SECURE_NO_WARNINGS)
endif()

if(NOT WIN32)
    target_link_libraries(rose_engine PRIVATE m)
endif()

# XDH data foundation, hash index and benchmark module
add_library(xdh_core STATIC
    src_c/timer.c
    src_c/seq_list.c
    src_c/data_io.c
    src_c/hash_table.c
    src_c/benchmark.c
)
target_include_directories(xdh_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src_c)
if(NOT WIN32)
    target_link_libraries(xdh_core PUBLIC m)
endif()

if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(xdh_core PRIVATE -Wall -Wextra -Werror -Wpedantic -Wvla)
    if(ENABLE_SANITIZERS)
        target_compile_options(xdh_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
        target_link_libraries(xdh_core PUBLIC -fsanitize=address,undefined)
    endif()
elseif(MSVC)
    target_compile_options(xdh_core PRIVATE /W4 /utf-8)
    target_compile_definitions(xdh_core PRIVATE _CRT_SECURE_NO_WARNINGS)
endif()

target_link_libraries(rose_engine PRIVATE xdh_core)

include(CTest)
if(BUILD_TESTING)
    # LWF max heap and KNN tests
    add_executable(test_max_heap_lwf tests/test_max_heap_lwf.c src_c/max_heap.c)
    target_include_directories(test_max_heap_lwf PRIVATE src_c)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(test_max_heap_lwf PRIVATE -Wall -Wextra -Wpedantic -Wvla)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_max_heap_lwf PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
            target_link_options(test_max_heap_lwf PRIVATE -fsanitize=address,undefined)
        endif()
    elseif(MSVC)
        target_compile_options(test_max_heap_lwf PRIVATE /W4 /utf-8)
        target_compile_definitions(test_max_heap_lwf PRIVATE _CRT_SECURE_NO_WARNINGS)
    endif()
    if(NOT WIN32)
        target_link_libraries(test_max_heap_lwf PRIVATE m)
    endif()
    add_test(NAME max_heap_lwf COMMAND test_max_heap_lwf)

    add_executable(test_knn_lwf tests/test_knn_lwf.c src_c/knn.c src_c/max_heap.c)
    target_include_directories(test_knn_lwf PRIVATE src_c)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(test_knn_lwf PRIVATE -Wall -Wextra -Wpedantic -Wvla)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_knn_lwf PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
            target_link_options(test_knn_lwf PRIVATE -fsanitize=address,undefined)
        endif()
    elseif(MSVC)
        target_compile_options(test_knn_lwf PRIVATE /W4 /utf-8)
        target_compile_definitions(test_knn_lwf PRIVATE _CRT_SECURE_NO_WARNINGS)
    endif()
    if(NOT WIN32)
        target_link_libraries(test_knn_lwf PRIVATE m)
    endif()
    add_test(NAME knn_lwf COMMAND test_knn_lwf)

    # XDH unit and benchmark smoke tests
    add_executable(test_xdh_core tests/test_xdh_core.c)
    target_link_libraries(test_xdh_core PRIVATE xdh_core)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(test_xdh_core PRIVATE -Wall -Wextra -Werror -Wpedantic -Wvla)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_xdh_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
            target_link_options(test_xdh_core PRIVATE -fsanitize=address,undefined)
        endif()
    elseif(MSVC)
        target_compile_options(test_xdh_core PRIVATE /W4 /utf-8)
        target_compile_definitions(test_xdh_core PRIVATE _CRT_SECURE_NO_WARNINGS)
    endif()
    add_test(NAME xdh_core_suite COMMAND test_xdh_core)

    add_executable(test_benchmark tests/test_benchmark.c)
    target_link_libraries(test_benchmark PRIVATE xdh_core)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(test_benchmark PRIVATE -Wall -Wextra -Werror -Wpedantic -Wvla)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_benchmark PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
            target_link_options(test_benchmark PRIVATE -fsanitize=address,undefined)
        endif()
    elseif(MSVC)
        target_compile_options(test_benchmark PRIVATE /W4 /utf-8)
        target_compile_definitions(test_benchmark PRIVATE _CRT_SECURE_NO_WARNINGS)
    endif()
    add_test(NAME benchmark_smoke COMMAND test_benchmark ${CMAKE_CURRENT_BINARY_DIR}/bench_smoke/bench.json)

    add_executable(test_confusion_graph tests/test_confusion_graph.c src_c/confusion_graph.c)
    target_include_directories(test_confusion_graph PRIVATE src_c)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(test_confusion_graph PRIVATE -Wall -Wextra -Wpedantic -Wvla)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_confusion_graph PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
            target_link_options(test_confusion_graph PRIVATE -fsanitize=address,undefined)
        endif()
    elseif(MSVC)
        target_compile_options(test_confusion_graph PRIVATE /W4 /utf-8)
        target_compile_definitions(test_confusion_graph PRIVATE _CRT_SECURE_NO_WARNINGS)
    endif()
    add_test(NAME confusion_graph_suite COMMAND test_confusion_graph)
endif()
