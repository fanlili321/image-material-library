#!/usr/bin/env python3
"""OCR newly discovered PPT pages from one synchronization run."""

import argparse
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

import pytesseract
from PIL import Image


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "library.db"
ALLOWED_SOURCES = ("ppt_jpegs", "private_jpegs", "speech_jpegs", "version_sheet_jpegs")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", required=True, help="本次同步开始时间，格式 YYYY-MM-DD HH:MM:SS")
    args = parser.parse_args()
    datetime.strptime(args.since, "%Y-%m-%d %H:%M:%S")

    if not shutil.which("tesseract"):
        raise SystemExit("tesseract unavailable; OCR was not executed")

    languages = set(pytesseract.get_languages(config=""))
    language = "chi_sim+eng" if "chi_sim" in languages else "eng"
    conn = sqlite3.connect(DB_PATH)
    placeholders = ",".join("?" for _ in ALLOWED_SOURCES)
    rows = conn.execute(
        f"""
        SELECT id, relative_path FROM inbox_items
        WHERE created_at >= ?
          AND source_group IN ({placeholders})
          AND status NOT IN ('missing', 'skipped')
          AND TRIM(COALESCE(ocr_text, '')) = ''
        ORDER BY created_at, relative_path
        """,
        (args.since, *ALLOWED_SOURCES),
    ).fetchall()

    completed = failed = empty = 0
    errors = []
    for item_id, relative_path in rows:
        try:
            with Image.open(BASE_DIR / relative_path) as image:
                text = pytesseract.image_to_string(image, lang=language).strip()
            conn.execute(
                "UPDATE inbox_items SET ocr_text=?, processed_at=? WHERE id=?",
                (text, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), item_id),
            )
            completed += 1
            if not text:
                empty += 1
        except Exception as exc:
            failed += 1
            errors.append({"path": relative_path, "error": f"{type(exc).__name__}: {exc}"})
    conn.commit()

    remaining = conn.execute(
        f"""
        SELECT COUNT(*) FROM inbox_items
        WHERE created_at >= ?
          AND source_group IN ({placeholders})
          AND status NOT IN ('missing', 'skipped')
          AND TRIM(COALESCE(ocr_text, '')) = ''
        """,
        (args.since, *ALLOWED_SOURCES),
    ).fetchone()[0]
    conn.close()

    result = {
        "since": args.since,
        "language": language,
        "selected": len(rows),
        "completed": completed,
        "empty_text": empty,
        "failed": failed,
        "remaining_without_ocr": remaining,
        "errors": errors[:20],
    }
    print(json.dumps(result, ensure_ascii=False))
    if failed or remaining:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
