#!/usr/bin/env python3
"""白名单打包提交材料（Stage 7）。

用法：
  python src_py/package_submission.py --out-dir /home/mparker/Documents/PracticeWeek --group-no "<组号>"
  python src_py/package_submission.py --out-dir /tmp --draft          # 预览草稿测试打包

- 默认（正式）模式：要求 5 人 P1P2 confirmed 全 true、student_info 非占位、终稿报告与 PPT 已生成且通过占位符扫描。
- --draft：放宽 confirmed / student_info 限制，zip 文件名与顶层文件夹名加 `_预览草稿` 后缀；任何模式下文件内容都不允许含 〔 【 等占位符。

白名单：只拷贝正式交付物（Line B）：src_c/、src_py/、tests/(排除 stub_handlers.c)、scripts/、artifacts/、正式 outputs/、report/ 终稿、docs/ 过程文档；
绝不包含 Line A 的 src/、native/、data/、results/，不含 13GB 原图、.zip/.pth/.npz/.npy、__pycache__、.git。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent

ROOT_FILES = [
    "CMakeLists.txt", "build.sh", "build.bat", ".gitattributes", ".gitignore",
    "README.md", "requirements-core.txt", "requirements-extract.txt", "requirements.txt",
]

ARTIFACT_FILES = [
    "features_deep_512.bin", "features_trad_18.bin",
    "deep_512_norm.json", "norm_stats_trad_18.json", "feature_meta.json",
    "split_manifest.csv", "samples_meta.csv", "excluded_samples.csv",
    "demo_samples_index.csv",
]

OUTPUT_FILES = [
    # 矩阵与预测/误分
    "cm_trad.csv", "cm_deep.csv", "cm_trad_sort.csv", "cm_deep_sort.csv", "cm_deep_scan.csv", "cm_trad_scan.csv",
    "pred_trad.csv", "pred_deep.csv", "pred_trad_sort.csv", "pred_deep_sort.csv", "pred_deep_scan.csv", "pred_trad_scan.csv",
    "err_trad.csv", "err_deep.csv", "err_trad_sort.csv", "err_deep_sort.csv", "err_deep_scan.csv", "err_trad_scan.csv",
    # 选参与参数
    "select_k.csv", "select_k_deep.csv", "select_k_trad.csv", "select_k_all_deep.csv", "select_k_all_trad.csv",
    "frozen_params.json",
    # 核验与基准
    "verify_equiv_deep.json", "verify_equiv_trad.json", "equivalence_summary.json", "dump_vec_audit.json",
    "bench.json", "bench_trad.json",
    # 单图与防泄漏
    "predict_one.json", "predict_one_trad.json", "anti_leak_trad.json", "anti_leak_deep.json", "anti_leak_report.json",
    "param_change_demo.json", "s1_trace.json", "s2_trace.json", "test_ae_default.json", "test_ae_e1_5.json",
    # 划分与翻盘与总清单
    "flip_cases.csv", "dataset_audit.json", "split_summary.json", "formal_manifest.json",
]

FIGURE_FILES = [
    "fig1_system_architecture.png", "figS1_hash_collision.png", "figS2_maxheap_siftdown.png",
    "figA1_knn_heap_flowchart.png", "fig2_bench_comparison.png", "fig3_single_predict_demo.png",
    "cm_dual_comparison.png", "err_gallery.png", "figA3_code_log.png",
]
OPTIONAL_FIGURES = ["ppt_five_classes.png"]

DOC_FILES = [
    "CONTRACTS_CHY.md", "DEFENSE_QA_GUIDE.md", "MAINLINE.md", "RELEASE_v0.2-data.md",
]
DOC_DIRS = ["design", "analysis", "reviews"]
FORBIDDEN_MARKERS = ["〔", "〕", "【", "{{BIND", "{{FIG", "待填"]
FORBIDDEN_PARTS = {"src", "native", "data", "results", "__pycache__", ".git"}
FORBIDDEN_SUFFIX = {".npy", ".npz", ".zip", ".pth"}


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_student_info(errors: List[str]) -> Dict[str, Any]:
    p = ROOT / "configs" / "student_info.json"
    if not p.is_file():
        errors.append("缺少 configs/student_info.json")
        return {}
    try:
        info = read_json(p)
    except Exception as exc:
        errors.append(f"configs/student_info.json 解析失败: {exc}")
        return {}
    for k in ("major", "class_name", "group_no", "teacher", "start_end_date", "submit_date"):
        v = str(info.get(k, "")).strip()
        if not v or "【" in v or "〔" in v:
            errors.append(f"student_info.{k} 未填真实值或仍含占位符: {v!r}")
    for m in ("YB", "XDH", "LWF", "CHY", "HJC"):
        mm = info.get("members", {}).get(m, {})
        for k in ("name", "student_id"):
            v = str(mm.get(k, "")).strip()
            if not v or "【" in v or "〔" in v:
                errors.append(f"student_info.members.{m}.{k} 未填真实值或仍含占位符: {v!r}")
    return info


def check_confirmed(errors: List[str], draft: bool) -> None:
    p12 = ROOT / "docs" / "process_logs" / "P1P2"
    missing = []
    for m in ("YB", "XDH", "LWF", "CHY", "HJC"):
        f = p12 / f"{m}.json"
        if not f.is_file():
            errors.append(f"缺少 7.5 数据文件: {f}")
            continue
        try:
            d = read_json(f)
        except Exception as exc:
            errors.append(f"{f} 解析失败: {exc}")
            continue
        if not draft and not bool(d.get("confirmed")):
            missing.append(m)
    if missing:
        errors.append(
            f"5 人 7.5 确认未收齐（confirmed=false）: {', '.join(missing)}；"
            "请收齐后再打正式包，或先用 --draft 测试打包流程"
        )


def check_text_no_markers(text: str, where: str, errors: List[str]) -> None:
    for bad in FORBIDDEN_MARKERS:
        if bad in text:
            errors.append(f"{where}: 含禁用占位符 {bad!r}")
            return


def check_docx(path: Path, errors: List[str]) -> None:
    if not path.is_file():
        errors.append(f"缺少终稿报告 docx: {path}")
        return
    import zipfile as _z
    with _z.ZipFile(path) as z:
        for n in z.namelist():
            if n.startswith("word/") and n.endswith(".xml"):
                x = z.read(n).decode("utf-8", errors="replace")
                for bad in FORBIDDEN_MARKERS:
                    if bad in x:
                        errors.append(f"报告 {path.name} {n}: 含禁用占位符 {bad!r}")
                        return
    try:
        import docx
        d = docx.Document(str(path))
        n_tables = len(d.tables)
        if n_tables < 50:
            errors.append(f"报告表格数 {n_tables} < 50（疑似未按官方模板生成）")
    except Exception as exc:
        errors.append(f"报告 docx 无法用 python-docx 解析: {exc}")


def check_pptx(path: Path, errors: List[str]) -> None:
    if not path.is_file():
        errors.append(f"缺少答辩 PPT: {path}")
        return
    try:
        from pptx import Presentation
        prs = Presentation(str(path))
        if len(prs.slides) < 10:
            errors.append(f"PPT 页数 {len(prs.slides)} < 10")
        for idx, slide in enumerate(prs.slides, start=1):
            texts = []
            for sh in slide.shapes:
                if getattr(sh, "has_text_frame", False):
                    texts.append(sh.text_frame.text)
            if slide.has_notes_slide:
                texts.append(slide.notes_slide.notes_text_frame.text)
            joined = "\n".join(texts)
            for bad in FORBIDDEN_MARKERS:
                if bad in joined:
                    errors.append(f"PPT 第 {idx} 页含禁用占位符 {bad!r}")
    except Exception as exc:
        errors.append(f"PPT 无法解析: {exc}")


def check_artifacts(errors: List[str]) -> None:
    deep = ROOT / "artifacts" / "features_deep_512.bin"
    trad = ROOT / "artifacts" / "features_trad_18.bin"
    meta = ROOT / "artifacts" / "samples_meta.csv"
    if not deep.is_file() or deep.stat().st_size != 5034008:
        errors.append(f"features_deep_512.bin 大小不符: {deep.stat().st_size if deep.is_file() else 'missing'}")
    if not trad.is_file() or trad.stat().st_size != 177000:
        errors.append(f"features_trad_18.bin 大小不符: {trad.stat().st_size if trad.is_file() else 'missing'}")
    if meta.is_file():
        n = len(meta.read_text(encoding="utf-8").splitlines())
        if n != 2459:
            errors.append(f"samples_meta.csv 行数 {n} != 2459")
    else:
        errors.append("缺少 artifacts/samples_meta.csv")


def resolve_report_paths(draft: bool) -> tuple[Path, Path]:
    report = ROOT / "report" / "玫瑰花叶病虫害检测系统_课程设计报告.docx"
    ppt = ROOT / "report" / "玫瑰花叶病虫害检测系统_答辩PPT.pptx"
    if draft:
        preview = ROOT / "outputs" / "report_draft_preview.docx"
        if preview.is_file():
            report = preview
    return report, ppt


def stage_files(stage_root: Path, report_path: Path, ppt_path: Path, draft: bool,
                errors: List[str]) -> None:
    # root
    for name in ROOT_FILES:
        p = ROOT / name
        if p.is_file():
            copy_file(p, stage_root / name)
        elif name not in (".gitignore",):
            errors.append(f"缺少根文件: {name}")

    # configs
    for name in ("configs/default.json", "configs/student_info.json"):
        p = ROOT / name
        if p.is_file():
            try:
                read_json(p)
            except Exception as exc:
                errors.append(f"{name} 不是合法 JSON: {exc}")
            copy_file(p, stage_root / name)
        else:
            errors.append(f"缺少 {name}")

    # src_c / src_py / tests / scripts
    for p in sorted((ROOT / "src_c").glob("*")):
        if p.is_file() and p.suffix in (".c", ".h"):
            copy_file(p, stage_root / "src_c" / p.name)
    for p in sorted((ROOT / "src_py").glob("*.py")):
        copy_file(p, stage_root / "src_py" / p.name)
    for p in sorted((ROOT / "tests").glob("*")):
        if p.is_file() and p.suffix in (".c", ".py") and p.name != "stub_handlers.c":
            copy_file(p, stage_root / "tests" / p.name)
    for p in sorted((ROOT / "scripts").glob("*.sh")):
        copy_file(p, stage_root / "scripts" / p.name)

    # artifacts
    for name in ARTIFACT_FILES:
        p = ROOT / "artifacts" / name
        if p.is_file():
            copy_file(p, stage_root / "artifacts" / name)
        else:
            errors.append(f"缺少 artifacts/{name}")
    demo_dir = ROOT / "artifacts" / "demo_samples"
    demo_jpgs = sorted(demo_dir.glob("*.jpg")) if demo_dir.is_dir() else []
    if len(demo_jpgs) != 25:
        errors.append(f"artifacts/demo_samples 应有 25 张 jpg，实际 {len(demo_jpgs)}")
    for p in demo_jpgs:
        copy_file(p, stage_root / "artifacts" / "demo_samples" / p.name)

    # outputs（正式文件白名单）
    for name in OUTPUT_FILES:
        p = ROOT / "outputs" / name
        if p.is_file():
            copy_file(p, stage_root / "outputs" / name)
        else:
            errors.append(f"缺少 outputs/{name}")
    for name in FIGURE_FILES:
        p = ROOT / "outputs" / "figures" / name
        if not p.is_file() or p.stat().st_size <= 10000:
            errors.append(f"缺少或过小的正式图: outputs/figures/{name}")
        else:
            copy_file(p, stage_root / "outputs" / "figures" / name)
    for name in OPTIONAL_FIGURES:
        p = ROOT / "outputs" / "figures" / name
        if p.is_file():
            copy_file(p, stage_root / "outputs" / "figures" / name)
    logs_dir = ROOT / "outputs" / "formal_logs"
    if logs_dir.is_dir():
        for p in sorted(logs_dir.glob("*.log")):
            copy_file(p, stage_root / "outputs" / "formal_logs" / p.name)

    # report & ppt
    if not report_path.is_file():
        errors.append(f"缺少终稿报告: {report_path}")
    else:
        copy_file(report_path, stage_root / "report" / "玫瑰花叶病虫害检测系统_课程设计报告.docx")
    if not ppt_path.is_file():
        errors.append(f"缺少答辩 PPT: {ppt_path}")
    else:
        copy_file(ppt_path, stage_root / "report" / "玫瑰花叶病虫害检测系统_答辩PPT.pptx")

    # docs
    for name in DOC_FILES:
        p = ROOT / "docs" / name
        if p.is_file():
            copy_file(p, stage_root / "docs" / name)
        else:
            errors.append(f"缺少 docs/{name}")
    for dname in DOC_DIRS:
        d = ROOT / "docs" / dname
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file():
                    copy_file(p, stage_root / "docs" / dname / p.relative_to(d))
    pl = ROOT / "docs" / "process_logs"
    if pl.is_dir():
        for p in sorted(pl.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(pl)
            name = p.name
            if name == "PENDING_OWNER_CONFIRMATION.md" or name.startswith("_internal_"):
                continue
            if any(part.startswith("_internal_") for part in rel.parts):
                continue
            copy_file(p, stage_root / "docs" / "process_logs" / rel)
    # Windows 复现步骤文档（若存在）
    win_doc = ROOT / "docs" / "WINDOWS_复现步骤_HJC_CHY.md"
    if win_doc.is_file():
        copy_file(win_doc, stage_root / "docs" / win_doc.name)


def verify_zip(zip_path: Path, errors: List[str]) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        if not names:
            errors.append("zip 为空")
            return
        for n in names:
            parts = n.split("/")
            for part in parts:
                if part in FORBIDDEN_PARTS:
                    errors.append(f"zip 含禁止路径: {n}")
                    break
            if Path(n).suffix.lower() in FORBIDDEN_SUFFIX:
                errors.append(f"zip 含禁止后缀: {n}")
            if n.endswith("tests/stub_handlers.c"):
                errors.append(f"zip 含 tests/stub_handlers.c: {n}")
        # 顶层只能有一个文件夹
        tops = {n.split("/")[0] for n in names}
        if len(tops) != 1:
            errors.append(f"zip 顶层不是单一文件夹: {sorted(tops)[:5]}")
        # 检查交付数据/文档类文件内是否残留占位符（源码/测试代码里出现这些字符属于正常逻辑，不做扫描）
        for n in names:
            is_data = ("/outputs/" in n and n.endswith((".csv", ".json"))) or "/docs/process_logs/P1P2/" in n or n.endswith("/README.md")
            if not is_data:
                continue
            txt = zf.read(n).decode("utf-8", errors="replace")
            for bad in ("〔", "【"):
                if bad in txt:
                    errors.append(f"zip 内 {n}: 含占位符 {bad!r}")
                    break


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="白名单打包提交材料")
    p.add_argument("--out-dir", type=Path, required=True, help="输出目录（例如 /home/mparker/Documents/PracticeWeek）")
    p.add_argument("--group-no", type=str, default=None, help="小组编号（正式提交用）")
    p.add_argument("--draft", action="store_true", help="预览草稿模式（放宽 confirmed/学生信息限制，文件名加 _预览草稿）")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    errors: List[str] = []

    if not args.draft:
        check_student_info(errors)
        check_confirmed(errors, draft=False)
    else:
        check_confirmed(errors, draft=True)
    check_artifacts(errors)
    report_path, ppt_path = resolve_report_paths(args.draft)
    check_docx(report_path, errors)
    check_pptx(ppt_path, errors)

    if errors:
        print("[PACKAGE FAIL] 打包前硬门禁未通过:", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        return 1

    folder = "选题3_方案三_玫瑰花叶病虫害检测系统"
    if args.group_no:
        folder += f"_第{args.group_no}组"
    if args.draft:
        folder += "_预览草稿"

    args.out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = args.out_dir / f"{folder}.zip"
    if zip_path.exists():
        zip_path.unlink()

    with tempfile.TemporaryDirectory(prefix="rose_submit_stage_") as td:
        stage_root = Path(td) / folder
        stage_root.mkdir(parents=True, exist_ok=True)
        stage_files(stage_root, report_path, ppt_path, args.draft, errors)
        if errors:
            print("[PACKAGE FAIL] 拷贝阶段发现问题:", file=sys.stderr)
            for e in errors:
                print("  -", e, file=sys.stderr)
            return 1
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(stage_root.rglob("*")):
                if p.is_file():
                    arc = f"{folder}/{p.relative_to(stage_root).as_posix()}"
                    zf.write(p, arcname=arc)

    verify_zip(zip_path, errors)
    if errors:
        print("[PACKAGE FAIL] zip 校验未通过:", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        return 1

    size = zip_path.stat().st_size
    import hashlib
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    with zipfile.ZipFile(zip_path) as zf:
        n = len([x for x in zf.namelist() if not x.endswith("/")])
    print(f"[PACKAGE OK] {zip_path}")
    print(f"  files={n}  size={size} B ({size / 1024 / 1024:.2f} MiB)  sha256={sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
