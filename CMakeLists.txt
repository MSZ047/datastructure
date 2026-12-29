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
    src_c/max_heap.c
    src_c/knn.c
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

include(CTest)
if(BUILD_TESTING)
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
    endif()
    if(NOT WIN32)
        target_link_libraries(test_max_heap_lwf PRIVATE m)
        target_link_libraries(test_knn_lwf PRIVATE m)
    endif()
    add_test(NAME knn_lwf COMMAND test_knn_lwf)
endif()
