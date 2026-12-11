#!/usr/bin/env python3
"""
collect_gemini_gemma_context.py
Prikuplja postojeće isječke koda i konfiguracije isključivo za GEMINI i GEMMA
iz postojećeg pipeline-a, uz audit log, statistiku i progress bar.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Set, Tuple


TARGET_FILES: List[str] = [
    "api_fleet.py",
    "dev_api.json",
    "quota_cooldowns.json",
    "network/http_client.py",
    "network/provider_router.py",
]

SEARCH_PATTERNS: List[str] = [
    r"\bGEMINI\b",
    r"\bGEMMA\b",
    r"get_active_model",
    r"model_cooldowns",
    r"model_rpd",
]


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def render_progress(done: int, total: int, width: int = 30) -> str:
    if total <= 0:
        return f"[{'-' * width}]   0.0% (0/0)"
    ratio = max(0.0, min(1.0, done / total))
    filled = int(round(ratio * width))
    return f"[{'#' * filled}{'-' * (width - filled)}] {ratio * 100:5.1f}% ({done}/{total})"


def audit_log(level: str, code: str, msg: str) -> None:
    print(f"[{now_ts()}] [{level}] [{code}] {msg}", file=sys.stderr, flush=True)


def extract_window_lines(lines: List[str], center_idx: int, radius: int = 18) -> Tuple[int, int]:
    start = max(0, center_idx - radius)
    end = min(len(lines), center_idx + radius + 1)
    return start, end


def merge_intervals(intervals: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda x: (x[0], x[1]))
    merged: List[Tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 2:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def inspect_file(file_path: Path, regex: re.Pattern[str]) -> Dict[str, object]:
    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    lines = raw_text.splitlines()
    total_lines = len(lines)

    # Za manje konfiguracione/fleet fajlove uzimamo kompletan sadržaj ili guste prozore
    if file_path.name in {"dev_api.json", "quota_cooldowns.json"} and total_lines <= 350:
        return {
            "path": str(file_path),
            "total_lines": total_lines,
            "mode": "full",
            "hit_count": total_lines,
            "blocks": [(1, total_lines, lines)],
        }

    hit_indices: List[int] = []
    for idx, line in enumerate(lines):
        if regex.search(line):
            hit_indices.append(idx)

    raw_intervals: List[Tuple[int, int]] = []
    for h_idx in hit_indices:
        s, e = extract_window_lines(lines, h_idx, radius=20)
        raw_intervals.append((s, e))

    merged = merge_intervals(raw_intervals)
    blocks: List[Tuple[int, int, List[str]]] = []
    for s, e in merged:
        blocks.append((s + 1, e, lines[s:e]))

    return {
        "path": str(file_path),
        "total_lines": total_lines,
        "mode": "windows",
        "hit_count": len(hit_indices),
        "blocks": blocks,
    }


def collect_context(root_dir: Path, out_file: Path) -> Dict[str, int]:
    t0 = time.perf_counter()
    compiled = re.compile("|".join(SEARCH_PATTERNS), flags=re.IGNORECASE)

    candidates: List[Path] = []
    seen: Set[Path] = set()

    for rel in TARGET_FILES:
        p = (root_dir / rel).resolve()
        if p.exists() and p.is_file() and p not in seen:
            seen.add(p)
            candidates.append(p)

    # Dodatno skeniraj .py i .json fajlove ako su u root-u ili podfolderima i imaju GEMINI/GEMMA/get_active_model
    extra_scan: List[Path] = []
    for ext in ("*.py", "*.json"):
        for p in sorted(root_dir.rglob(ext)):
            if p.resolve() in seen:
                continue
            if any(part.startswith(".") or part in {"venv", ".venv", "__pycache__", "node_modules"} for part in p.parts):
                continue
            extra_scan.append(p)

    total_to_check = len(candidates) + len(extra_scan)
    processed = 0
    inspected_results: List[Dict[str, object]] = []
    missing_targets: List[str] = [rel for rel in TARGET_FILES if not (root_dir / rel).exists()]

    audit_log("INFO", "SCAN_START", f"Root={root_dir} | Ciljanih={len(candidates)} | Dodatnih={len(extra_scan)}")
    print(f"[PROGRESS] {render_progress(0, total_to_check)}", file=sys.stderr, flush=True)

    for p in candidates:
        res = inspect_file(p, compiled)
        inspected_results.append(res)
        processed += 1
        audit_log("INFO", "TARGET_SCANNED", f"{p.relative_to(root_dir)} -> pogodaka={res['hit_count']}, blokova={len(res['blocks'])}")
        print(f"[PROGRESS] {render_progress(processed, total_to_check)}", file=sys.stderr, flush=True)

    for p in extra_scan:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            processed += 1
            audit_log("WARN", "READ_SKIP", f"{p}: {exc}")
            continue

        if compiled.search(text):
            res = inspect_file(p, compiled)
            # Bilježimo samo ako ima direktan pogodak i nije već u TARGET_FILES
            if int(res["hit_count"]) > 0:
                inspected_results.append(res)
                audit_log("INFO", "EXTRA_HIT", f"{p.relative_to(root_dir)} -> pogodaka={res['hit_count']}")
        processed += 1
        if processed % 15 == 0 or processed == total_to_check:
            print(f"[PROGRESS] {render_progress(processed, total_to_check)}", file=sys.stderr, flush=True)

    output_lines: List[str] = [
        "=== SKRIPTORIJ GEMINI / GEMMA KONTEKST PAKET ===",
        f"Generated UTC: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Root: {root_dir}",
        f"Missing primary targets: {', '.join(missing_targets) if missing_targets else 'NONE'}",
        f"Inspected files with data: {len(inspected_results)}",
        "",
    ]

    total_blocks = 0
    for item in inspected_results:
        rel_name = Path(str(item["path"])).relative_to(root_dir) if str(item["path"]).startswith(str(root_dir)) else item["path"]
        blocks = item["blocks"]  # type: ignore[assignment]
        total_blocks += len(blocks)  # type: ignore[arg-type]
        output_lines.append(f"--- FILE: {rel_name} (lines={item['total_lines']}, hits={item['hit_count']}, mode={item['mode']}) ---")
        for start_line, end_line, block_lines in blocks:  # type: ignore[misc]
            output_lines.append(f"[Lines {start_line}-{end_line}]")
            for offset, content in enumerate(block_lines):
                line_no = start_line + offset
                output_lines.append(f"{line_no:5d}: {content}")
            output_lines.append("")
        output_lines.append("=" * 72)
        output_lines.append("")

    final_text = "\n".join(output_lines)
    out_file.write_text(final_text, encoding="utf-8")
    elapsed = time.perf_counter() - t0

    audit_log(
        "INFO",
        "EXPORT_DONE",
        f"Sačuvano u {out_file} ({len(final_text)} chars, {total_blocks} blokova) za {elapsed:.2f}s",
    )

    # Ispis kratkog izvještaja i na stdout radi lakšeg kopiranja
    print(final_text)

    return {
        "files_included": len(inspected_results),
        "total_blocks": total_blocks,
        "bytes_written": len(final_text.encode("utf-8")),
        "elapsed_sec": round(elapsed, 2),
    }


def main() -> None:
    root = Path.cwd()
    out_path = root / "gemini_gemma_paket.txt"
    stats = collect_context(root, out_path)
    audit_log("INFO", "STATS", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
