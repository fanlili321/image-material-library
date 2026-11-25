#!/usr/bin/env python3
"""Repair recoverable page numbers and retire the known speech mockup image."""

import json
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from search_index import BASE_DIR, DB_PATH, rebuild_index


def main():
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = BASE_DIR / 'backups' / f'library-before-page-source-repair-{stamp}.db'
    source = sqlite3.connect(DB_PATH)
    destination = sqlite3.connect(backup)
    source.backup(destination)
    destination.close()
    relative = 'speech_jpegs/20221102b/手机样机.png'
    row = source.execute('SELECT id FROM inbox_items WHERE relative_path=?', (relative,)).fetchone()
    if row:
        old = BASE_DIR / relative
        new = BASE_DIR / 'recycle' / 'non_ppt_materials' / stamp / relative
        new.parent.mkdir(parents=True, exist_ok=True)
        if old.is_file():
            shutil.move(str(old), str(new))
        source.execute('DELETE FROM inbox_items WHERE id=?', (row[0],))
    result = rebuild_index(source)
    repaired = source.execute("""SELECT COUNT(*) FROM inbox_items
        WHERE source_group='ppt_jpegs' AND relative_path LIKE 'ppt_jpegs/ep215/%的副本.jpeg'
          AND page_number BETWEEN 1 AND 10""").fetchone()[0]
    source.execute('''INSERT INTO audit_log(id,action,target_type,target_id,detail,created_at)
                      VALUES(?,?,?,?,?,?)''', (
        str(uuid.uuid4()), 'repair_page_sources', 'inbox_batch', stamp,
        json.dumps({'repaired_ep215': repaired, 'retired': relative if row else ''}, ensure_ascii=False),
        datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    ))
    source.commit()
    source.close()
    print(json.dumps({'repaired_ep215': repaired, 'retired_mockup': bool(row),
                      'backup': str(backup), 'index': result}, ensure_ascii=False))


if __name__ == '__main__':
    main()
