#!/usr/bin/env python3
import hashlib
import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
SOURCE_DIRS = (
    'ppt_jpegs',
    'private_jpegs',
    'speech_jpegs',
    'version_sheet_jpegs',
)
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg'}


def timestamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def indexed_hashes(conn):
    result = {}
    rows = conn.execute('''
        SELECT a.id, v.filename
        FROM assets a JOIN versions v ON v.asset_id=a.id AND v.is_current=1
    ''').fetchall()
    for asset_id, filename in rows:
        path = BASE_DIR / 'static' / 'uploads' / filename
        if path.is_file():
            result.setdefault(sha256_file(path), asset_id)
    return result


def scan_library():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('PRAGMA busy_timeout=120000')
    conn.execute('PRAGMA journal_mode=WAL')
    asset_by_hash = indexed_hashes(conn)
    seen_raw_hash = {}
    existing = {
        row[0]: row[1]
        for row in conn.execute('SELECT relative_path, id FROM inbox_items')
    }
    scanned = inserted = updated = 0
    present_paths = set()
    ts = timestamp()

    for source_group in SOURCE_DIRS:
        root = BASE_DIR / source_group
        if not root.exists():
            continue
        for path in root.rglob('*'):
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
                continue
            scanned += 1
            relative = path.relative_to(BASE_DIR).as_posix()
            present_paths.add(relative)
            digest = sha256_file(path)
            duplicate_asset_id = asset_by_hash.get(digest)
            duplicate_inbox_id = seen_raw_hash.get(digest)
            if duplicate_asset_id:
                status = 'duplicate_indexed'
            elif duplicate_inbox_id:
                status = 'duplicate_raw'
            else:
                status = 'pending'

            item_id = existing.get(relative) or str(uuid.uuid4())
            if not duplicate_inbox_id:
                seen_raw_hash[digest] = item_id
            old = conn.execute(
                'SELECT status, imported_asset_id FROM inbox_items WHERE id=?', (item_id,)
            ).fetchone()
            if old and old[0] in ('imported', 'skipped') and old[1]:
                status = old[0]
            elif old and old[0] == 'skipped':
                status = 'skipped'
            values = (
                source_group, path.name, path.stat().st_size, digest, status,
                duplicate_asset_id, duplicate_inbox_id, ts, item_id
            )
            if old:
                conn.execute('''
                    UPDATE inbox_items
                    SET source_group=?,filename=?,size=?,sha256=?,status=?,
                        duplicate_asset_id=?,duplicate_inbox_id=?,updated_at=?
                    WHERE id=?
                ''', values)
                updated += 1
            else:
                conn.execute('''
                    INSERT INTO inbox_items
                    (id,relative_path,source_group,filename,size,sha256,status,
                     duplicate_asset_id,duplicate_inbox_id,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ''', (
                    item_id, relative, source_group, path.name, path.stat().st_size,
                    digest, status, duplicate_asset_id, duplicate_inbox_id, ts, ts
                ))
                inserted += 1

            sidecar = path.with_suffix('.txt')
            if sidecar.is_file():
                try:
                    conn.execute('UPDATE inbox_items SET ocr_text=? WHERE id=?',
                                 (sidecar.read_text(encoding='utf-8').strip(), item_id))
                except OSError:
                    pass

    missing = 0
    for relative, item_id in existing.items():
        if relative not in present_paths:
            conn.execute(
                "UPDATE inbox_items SET status='missing',updated_at=? WHERE id=?",
                (ts, item_id)
            )
            missing += 1
    conn.commit()
    from search_index import rebuild_index
    search_index = rebuild_index(conn)
    counts = dict(conn.execute(
        'SELECT status,COUNT(*) FROM inbox_items GROUP BY status'
    ).fetchall())
    conn.close()
    from page_taxonomy import classify_all
    taxonomy = classify_all()
    return {
        'scanned': scanned,
        'inserted': inserted,
        'updated': updated,
        'missing': missing,
        'counts': counts,
        'search_index': search_index,
        'taxonomy': taxonomy,
    }


if __name__ == '__main__':
    print(scan_library())
