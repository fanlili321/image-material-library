#!/usr/bin/env python3
"""Detect and recoverably remove clearly useless pending candidate images."""

import argparse
import json
import re
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageStat


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
VALUATION_PATTERN = re.compile(r'估值表')
SCREEN_RECORDING_PATTERN = re.compile(
    r'屏幕录制|屏幕录像|录屏|screen.?record|rpreplay|手机截屏|手机截图', re.I
)


def black_image(path):
    with Image.open(path) as image:
        sample = image.convert('RGB')
        sample.thumbnail((96, 96))
        gray = sample.convert('L')
        mean = ImageStat.Stat(gray).mean[0]
        histogram = gray.histogram()
        total = sum(histogram)
        dark_ratio = sum(histogram[:26]) / total if total else 0
    return mean < 18 and dark_ratio > 0.90, mean, dark_ratio


def scan():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id,relative_path,filename,source_group FROM inbox_items WHERE status='pending'"
    ).fetchall()
    conn.close()
    matches = []
    errors = []
    for item_id, relative_path, filename, source_group in rows:
        text = f'{relative_path} {filename}'
        reasons = []
        if VALUATION_PATTERN.search(text):
            reasons.append('valuation_table')
        if SCREEN_RECORDING_PATTERN.search(text):
            reasons.append('screen_recording')
        path = BASE_DIR / relative_path
        if path.is_file():
            try:
                is_black, mean, dark_ratio = black_image(path)
                if is_black:
                    reasons.append('black_image')
            except Exception as exc:
                errors.append({'path': relative_path, 'error': str(exc)})
        if reasons:
            matches.append({
                'id': item_id,
                'relative_path': relative_path,
                'filename': filename,
                'source_group': source_group,
                'reasons': reasons,
            })
    return matches, errors


def apply_cleanup(matches):
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    recycle_root = BASE_DIR / 'recycle' / 'candidate_cleanup' / stamp
    conn = sqlite3.connect(DB_PATH)
    moved = deleted_rows = 0
    try:
        for item in matches:
            source = BASE_DIR / item['relative_path']
            if source.is_file():
                target = recycle_root / item['relative_path']
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(target))
                moved += 1
            detail = json.dumps({
                'relative_path': item['relative_path'],
                'reasons': item['reasons'],
                'recycle_root': str(recycle_root.relative_to(BASE_DIR)),
            }, ensure_ascii=False)
            conn.execute(
                'INSERT INTO audit_log (id,action,target_type,target_id,detail,created_at) '
                'VALUES (?,?,?,?,?,?)',
                (str(uuid.uuid4()), 'candidate_auto_cleanup', 'inbox_item', item['id'],
                 detail, datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
            )
            deleted_rows += conn.execute(
                'DELETE FROM inbox_items WHERE id=? AND status=\'pending\'', (item['id'],)
            ).rowcount
        conn.commit()
    finally:
        conn.close()
    return {'moved': moved, 'deleted_rows': deleted_rows, 'recycle_root': str(recycle_root)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    matches, errors = scan()
    counts = {}
    for item in matches:
        for reason in item['reasons']:
            counts[reason] = counts.get(reason, 0) + 1
    result = {
        'mode': 'apply' if args.apply else 'dry_run',
        'matched': len(matches),
        'counts': counts,
        'samples': matches[:30],
        'errors': errors[:20],
    }
    if args.apply:
        result.update(apply_cleanup(matches))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
