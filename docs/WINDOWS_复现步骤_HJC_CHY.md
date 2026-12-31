# Windows 队友干净目录复现步骤（HJC / CHY 共用）

> 不需要 13GB 原图，不需要 PyTorch；只需要 Git、CMake、Python（3.10～3.13）与 C++ 编译环境（Visual Studio 2022 勾选“使用 C++ 的桌面开发”，或 MinGW-w64）。
> 把下面整段粘进 PowerShell 运行即可。跑完后把最后几屏输出（含 `test-ds` PASS、`equivalent":true`、中文预测结果、`"passed": true`）截图发群，作为 D10 双平台干净复现的 Windows 证据。

```powershell
# Windows PowerShell：干净目录复现（不需要 13GB 原图，不需要 PyTorch）
$ErrorActionPreference = "Stop"
$work = "$env:USERPROFILE\Desktop\rose_clean_check"
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Path $work | Out-Null
Set-Location $work

# 1. 拉最新 main（PR-1 / PR-2 合并后再跑，确保拿到全真实 handler 版本）
git clone https://github.com/MSZ047/datastructure.git repo
Set-Location "$work\repo"
git pull origin main

# 2. 建本地 Python 虚拟环境装轻量依赖（只跑传统特征/CLI 测试用）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements-core.txt

# 3. 下载并解压 v0.2-data 资产包（若网页手动下载了，把路径改成实际下载路径）
# 浏览器打开 https://github.com/MSZ047/datastructure/releases/tag/v0.2-data 下载 v0.2-data.zip 后：
$zip = "$env:USERPROFILE\Downloads\v0.2-data.zip"
Expand-Archive -Path $zip -DestinationPath . -Force

# 4. 用 CMake 编译（自动兼容 Visual Studio 多配置生成器和 MinGW 单配置生成器）
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure

# 5. 自动找到 rose_engine.exe 并跑真实自测与批量等价
$exe = (Get-ChildItem -Path build -Recurse -Filter rose_engine.exe | Select-Object -First 1).FullName
& $exe --version
& $exe test-ds
& $exe test-ae --e-dist 1.5
& $exe verify-equiv --feat artifacts/features_deep_512.bin --meta artifacts/samples_meta.csv --k 7

# 6. 用包内 demo_samples 里的图跑单图在线预测（无需原图、无需 PyTorch）与防泄漏改名测试
$demoImg = (Get-ChildItem artifacts\demo_samples\*.jpg | Select-Object -First 1).FullName
.\.venv\Scripts\python.exe src_py\demo_cli.py --engine $exe --image $demoImg --norm-stats artifacts/norm_stats_trad_18.json --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv --k 7 --backend heap --lookup hash
.\.venv\Scripts\python.exe src_py\demo_cli.py --engine $exe --image $demoImg --norm-stats artifacts/norm_stats_trad_18.json --feat artifacts/features_trad_18.bin --meta artifacts/samples_meta.csv --k 7 --anti-leak-test --json

Write-Host "==== WINDOWS CLEAN REPRODUCTION ALL DONE ====" -ForegroundColor Green
```

## 预期检查点

- `ctest` 5/5 通过（`max_heap_lwf`、`knn_lwf`、`xdh_core_suite`、`benchmark_smoke`、`confusion_graph_suite`）。
- `test-ds` 末尾出现 `=== DS selftest summary: 37 passed, 0 failed (stub_mode=false) ===` 与 `ALL DS SELFTESTS PASSED`（HJC 48 项 + DS 37 项）。
- `test-ae --e-dist 1.5` 输出 `"stub_mode":false`、`"predicted_label":1`（霜霉病）。
- `verify-equiv ... --k 7` 输出 `"equivalent":true`、`"queries_checked":491`。
- `demo_cli.py` 打印中文预测报告（预测类别、Top-K 近邻、票数、距离和、OpsCounter）。
- `demo_cli.py --anti-leak-test --json` 输出 `"passed": true`。

> 说明：`--k 7` 对应冻结参数 `configs/default.json` 的 `frozen_k`。如果在 Windows 上 `demo_cli.py` 报 `matplotlib` 相关错误，说明第 2 步 `pip install -r requirements-core.txt` 没成功，重跑一次即可（该文件已包含 numpy/pillow/matplotlib/python-docx/python-pptx/pytest）。
