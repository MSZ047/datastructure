cmake_minimum_required(VERSION 3.16)
project(rose_engine LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(ENABLE_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)

# Collect core C11 source files (add new modules here as teammates land PRs)
set(ROSE_ENGINE_SOURCES
    src_c/main.c
    src_c/label_map.c
    src_c/confusion_matrix.c
    src_c/test_cm.c
    src_c/cm_from_csv.c
)

# CHY CLI dispatch mode: link dev/test stubs until teammates add src_c/cli_bridge.c
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src_c/cli_bridge.c")
    list(APPEND ROSE_ENGINE_SOURCES src_c/cli_bridge.c)
else()
    message(STATUS "rose_engine: linking CHY dev/test stubs (tests/stub_handlers.c) until src_c/cli_bridge.c lands")
    list(APPEND ROSE_ENGINE_SOURCES tests/stub_handlers.c)
endif()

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
        target_link_options(xdh_core PUBLIC -fsanitize=address,undefined)
    endif()
endif()

enable_testing()

add_executable(test_xdh_core tests/test_xdh_core.c)
target_link_libraries(test_xdh_core PRIVATE xdh_core)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(test_xdh_core PRIVATE -Wall -Wextra -Werror -Wpedantic -Wvla)
    if(ENABLE_SANITIZERS)
        target_compile_options(test_xdh_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
    endif()
endif()
add_test(NAME xdh_core_suite COMMAND test_xdh_core)

add_executable(test_benchmark tests/test_benchmark.c)
target_link_libraries(test_benchmark PRIVATE xdh_core)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(test_benchmark PRIVATE -Wall -Wextra -Werror -Wpedantic -Wvla)
    if(ENABLE_SANITIZERS)
        target_compile_options(test_benchmark PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
    endif()
endif()
add_test(NAME benchmark_smoke COMMAND test_benchmark ${CMAKE_CURRENT_BINARY_DIR}/bench_smoke/bench.json)
