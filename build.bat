@echo off
setlocal

set "MODE=release"
if "%~1"=="--debug" set "MODE=debug"

if "%MODE%"=="debug" (
    set "BUILD_DIR=build-debug"
    cmake -S . -B "%BUILD_DIR%" -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Debug -DENABLE_SANITIZERS=OFF
) else (
    set "BUILD_DIR=build"
    cmake -S . -B "%BUILD_DIR%" -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release -DENABLE_SANITIZERS=OFF
)

if errorlevel 1 exit /b 1
cmake --build "%BUILD_DIR%"
if errorlevel 1 exit /b 1

echo Build OK (%MODE%): %BUILD_DIR%\rose_engine.exe
endlocal
