@echo off
setlocal
cd /d "%~dp0"

rem HJC Plan: build the two C11 modules and two command-line programs.
rem Use gcc (MinGW-w64) if available; otherwise fall back to ziglang (python -m ziglang cc).
where gcc >nul 2>nul
if %errorlevel%==0 (
    echo [build] using gcc
    gcc -std=c11 -O2 -Wall -Wextra -o test_cm.exe test_cm.c confusion_matrix.c label_map.c || exit /b 1
    gcc -std=c11 -O2 -Wall -Wextra -o cm_from_csv.exe cm_from_csv.c confusion_matrix.c label_map.c || exit /b 1
) else (
    echo [build] gcc not found, using python -m ziglang cc
    python -m ziglang cc -std=c11 -O2 -Wall -Wextra -o test_cm.exe test_cm.c confusion_matrix.c label_map.c || exit /b 1
    python -m ziglang cc -std=c11 -O2 -Wall -Wextra -o cm_from_csv.exe cm_from_csv.c confusion_matrix.c label_map.c || exit /b 1
)
echo [build] done: test_cm.exe, cm_from_csv.exe
endlocal
