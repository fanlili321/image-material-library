#!/usr/bin/env python3
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import imagehash
import pytesseract
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
def timestamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def compute_phashes(conn):
    rows = conn.execute(
        "SELECT id,relative_path FROM inbox_items WHERE phash IS NULL AND status<>'missing'"
    ).fetchall()
    completed = failed = 0
    for item_id, relative_path in rows:
        try:
            with Image.open(BASE_DIR / relative_path) as image:
                value = str(imagehash.phash(image.convert('RGB'), hash_size=8))
            conn.execute(
                'UPDATE inbox_items SET phash=?,processed_at=? WHERE id=?',
                (value, timestamp(), item_id)
            )
            completed += 1
        except Exception:
            failed += 1
        if (completed + failed) % 100 == 0:
            conn.commit()
    conn.commit()
    return completed, failed


def cluster_similar(conn, threshold=4):
    rows = conn.execute(
        """SELECT id,phash,relative_path FROM inbox_items
           WHERE phash IS NOT NULL AND status IN ('pending','skipped')
           ORDER BY relative_path"""
    ).fetchall()
    conn.execute(
        """UPDATE inbox_items
           SET similarity_group=NULL,similarity_distance=NULL,similarity_confidence=NULL"""
    )
    values = [(item_id, int(phash, 16), relative_path) for item_id, phash, relative_path in rows]
    popcount = [bin(value).count('1') for value in range(65536)]

    def hamming(left, right):
        value = left ^ right
        return (
            popcount[value & 0xffff]
            + popcount[(value >> 16) & 0xffff]
            + popcount[(value >> 32) & 0xffff]
            + popcount[(value >> 48) & 0xffff]
        )

    def confidence_for(left_path, right_path, distance):
        left = Path(left_path)
        right = Path(right_path)
        left_kind = left.parts[0] if left.parts else ''
        right_kind = right.parts[0] if right.parts else ''
        left_cover = left.name.lower().endswith(('.001.jpg', '.001.jpeg', '.001.png'))
        right_cover = right.name.lower().endswith(('.001.jpg', '.001.jpeg', '.001.png'))
        slide_deck_kinds = {'ppt_jpegs', 'private_jpegs'}
        if (left_cover and right_cover) or (
            left_kind == right_kind and left_kind in slide_deck_kinds
            and left.parent == right.parent
        ):
            return 'low'
        if left_kind == right_kind == 'speech_jpegs':
            return 'high' if distance <= 2 else 'medium'
        if left_kind == right_kind == 'academy_jpegs':
            return 'high' if distance <= 2 else 'medium'
        if left_kind == right_kind and left_kind in slide_deck_kinds:
            return 'medium' if distance <= 2 else 'low'
        return 'medium' if distance <= 2 else 'low'

    representatives = []
    groups = []
    for item_id, value, relative_path in values:
        for index, (_, representative, representative_path) in enumerate(representatives):
            distance = hamming(value, representative)
            if distance <= threshold:
                groups[index].append(
                    (item_id, distance, confidence_for(
                        representative_path, relative_path, distance
                    ))
                )
                break
        else:
            representatives.append((item_id, value, relative_path))
            groups.append([(item_id, 0, 'high')])
    multi_groups = [members for members in groups if len(members) > 1]
    for members in multi_groups:
        signature = '|'.join(sorted(item_id for item_id, _, _ in members))
        group_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'image-library:{signature}'))
        ranks = {'low': 1, 'medium': 2, 'high': 3}
        group_confidence = min(
            (confidence for _, _, confidence in members),
            key=lambda value: ranks[value]
        )
        conn.executemany(
            """UPDATE inbox_items
               SET similarity_group=?,similarity_distance=?,similarity_confidence=?
               WHERE id=?""",
            [(group_id, distance, group_confidence, item_id)
             for item_id, distance, _ in members]
        )
    conn.commit()
    return len(multi_groups), sum(len(group) for group in multi_groups)


def run_ocr(conn, limit):
    if limit <= 0:
        return 0, 0, False
    if not shutil.which('tesseract'):
        return 0, 0, False
    rows = conn.execute('''
        SELECT id,relative_path FROM inbox_items
        WHERE status='pending' AND processed_at IS NOT NULL
          AND TRIM(COALESCE(ocr_text,''))=''
        ORDER BY updated_at DESC LIMIT ?
    ''', (limit,)).fetchall()
    if not rows:
        return 0, 0, True
    completed = failed = 0
    languages = set(pytesseract.get_languages(config=''))
    language = 'chi_sim+eng' if 'chi_sim' in languages else 'eng'
    for item_id, relative_path in rows:
        try:
            with Image.open(BASE_DIR / relative_path) as image:
                text = pytesseract.image_to_string(image, lang=language).strip()
            conn.execute(
                'UPDATE inbox_items SET ocr_text=?,processed_at=? WHERE id=?',
                (text, timestamp(), item_id)
            )
            completed += 1
        except Exception:
            failed += 1
    conn.commit()
    return completed, failed, True


def process_library(ocr_limit=0):
    conn = sqlite3.connect(DB_PATH)
    visual_done, visual_failed = compute_phashes(conn)
    similar_groups, similar_items = cluster_similar(conn)
    ocr_done, ocr_failed, ocr_available = run_ocr(conn, ocr_limit)
    conn.close()
    return {
        'visual_completed': visual_done,
        'visual_failed': visual_failed,
        'similar_groups': similar_groups,
        'similar_items': similar_items,
        'ocr_completed': ocr_done,
        'ocr_failed': ocr_failed,
        'ocr_available': ocr_available,
    }


if __name__ == '__main__':
    print(process_library(ocr_limit=20))
