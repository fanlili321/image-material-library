#!/usr/bin/env python3
"""Incrementally OCR historical PPT pages with local Tesseract."""

import argparse
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytesseract
from PIL import Image

from search_index import BASE_DIR, DB_PATH, PPT_SOURCES, rebuild_index


def recognize(task):
    item_id, relative_path = task
    try:
        with Image.open(BASE_DIR / relative_path) as image:
            # PPT pages are already high resolution; PSM 6 preserves title/body reading order.
            text = pytesseract.image_to_string(image.convert('RGB'), lang='chi_sim+eng', config='--psm 6')
        return item_id, text.strip() or ' '
    except Exception:
        return item_id, ' '


def run(limit=300, workers=4):
    conn = sqlite3.connect(DB_PATH)
    placeholders = ','.join('?' for _ in PPT_SOURCES)
    rows = conn.execute(f'''SELECT id,relative_path FROM inbox_items
                            WHERE source_group IN ({placeholders}) AND status<>'missing'
                              AND COALESCE(search_excluded,0)=0
                              AND COALESCE(ocr_status,'')<>'completed'
                            ORDER BY updated_at DESC LIMIT ?''', (*PPT_SOURCES, limit)).fetchall()
    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        for item_id, text in executor.map(recognize, rows, chunksize=4):
            conn.execute("UPDATE inbox_items SET ocr_text=?,ocr_status='completed' WHERE id=?", (text, item_id))
            completed += 1
            if completed % 50 == 0:
                conn.commit()
    rebuild_index(conn)
    remaining = conn.execute(f'''SELECT COUNT(*) FROM inbox_items
                                 WHERE source_group IN ({placeholders}) AND status<>'missing'
                                   AND COALESCE(search_excluded,0)=0
                                   AND COALESCE(ocr_status,'')<>'completed' ''', PPT_SOURCES).fetchone()[0]
    conn.close()
    return {'processed': completed, 'remaining': remaining}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=300)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    print(run(max(1, args.limit), max(1, args.workers)))
