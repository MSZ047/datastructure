@echo off
setlocal EnableExtensions

set "MODE=release"
if /I "%~1"=="--debug" set "MODE=debug"

if /I "%MODE%"=="debug" (
    set "BUILD_DIR=build-debug"
    set "BUILD_TYPE=Debug"
) else (
    set "BUILD_DIR=build"
    set "BUILD_TYPE=Release"
)

where ninja >nul 2>nul
if not errorlevel 1 (
    set "GENERATOR=Ninja"
) else (
    set "GENERATOR=MinGW Makefiles"
)

cmake -S . -B "%BUILD_DIR%" -G "%GENERATOR%" -DCMAKE_BUILD_TYPE=%BUILD_TYPE% -DENABLE_SANITIZERS=OFF
if errorlevel 1 exit /b 1
cmake --build "%BUILD_DIR%"
if errorlevel 1 exit /b 1

echo Build OK (%MODE%): %BUILD_DIR%\rose_engine.exe
endlocal
