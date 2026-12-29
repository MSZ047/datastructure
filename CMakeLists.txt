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
