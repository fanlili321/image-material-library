#!/usr/bin/env python3
"""Retire non-PPT promotional images that were mixed into public-live folders."""

import json
import re
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
PATTERN = re.compile(r'预告|回放|回看|二维码|朋友圈|微信号|公众号|学院|个微|企微|直播间|长图|手机样机')


def main():
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = BASE_DIR / 'backups' / f'library-before-remove-non-ppt-{stamp}.db'
    backup.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(DB_PATH)
    destination = sqlite3.connect(backup)
    source.backup(destination)
    destination.close()
    source.row_factory = sqlite3.Row
    rows = source.execute("""SELECT id,relative_path,filename FROM inbox_items
        WHERE source_group='ppt_jpegs' AND status<>'missing'
          AND COALESCE(search_excluded,0)=0 AND page_number IS NULL""").fetchall()
    targets = [row for row in rows if PATTERN.search(row['filename'])]
    if len(targets) != 49:
        raise RuntimeError(f'安全检查失败：预期49张，实际匹配{len(targets)}张')
    recycle_root = BASE_DIR / 'recycle' / 'non_ppt_materials' / stamp
    moved = []
    for row in targets:
        old = BASE_DIR / row['relative_path']
        new = recycle_root / row['relative_path']
        new.parent.mkdir(parents=True, exist_ok=True)
        if old.is_file():
            shutil.move(str(old), str(new))
        source.execute('DELETE FROM inbox_items WHERE id=?', (row['id'],))
        moved.append(row['relative_path'])
    source.execute('''INSERT INTO audit_log(id,action,target_type,target_id,detail,created_at)
                      VALUES(?,?,?,?,?,?)''', (
        str(uuid.uuid4()), 'retire_non_ppt_materials', 'inbox_batch', stamp,
        json.dumps({'count': len(moved), 'recycle_root': str(recycle_root), 'files': moved}, ensure_ascii=False),
        datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    ))
    source.commit()
    source.close()
    print(json.dumps({'removed': len(moved), 'recycle_root': str(recycle_root),
                      'database_backup': str(backup)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
