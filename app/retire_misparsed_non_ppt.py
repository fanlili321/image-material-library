#!/usr/bin/env python3
"""Retire three non-PPT images previously misread as very large page numbers."""
import json, shutil, sqlite3, uuid
from datetime import datetime
from pathlib import Path
from search_index import BASE_DIR, DB_PATH, rebuild_index

TARGETS = (
    'ppt_jpegs/ep303/必学：个税汇算清缴开始了，如何操作享优惠？——长图20240312.png',
    'ppt_jpegs/ep114/WechatIMG1590.jpeg',
    'ppt_jpegs/ep115/WechatIMG1593.jpeg',
)

def main():
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
    conn=sqlite3.connect(DB_PATH)
    backup=BASE_DIR/'backups'/f'library-before-provenance-repair-{stamp}.db'
    out=sqlite3.connect(backup); conn.backup(out); out.close()
    moved=[]
    for relative in TARGETS:
        row=conn.execute('SELECT id FROM inbox_items WHERE relative_path=?',(relative,)).fetchone()
        if not row: continue
        old=BASE_DIR/relative; new=BASE_DIR/'recycle'/'non_ppt_materials'/stamp/relative
        new.parent.mkdir(parents=True,exist_ok=True)
        if old.is_file(): shutil.move(str(old),str(new))
        conn.execute('DELETE FROM inbox_items WHERE id=?',(row[0],)); moved.append(relative)
    rebuild_index(conn)
    conn.execute('INSERT INTO audit_log VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),'repair_provenance','inbox_batch',stamp,json.dumps(moved,ensure_ascii=False),datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit();conn.close();print(json.dumps({'retired':moved,'backup':str(backup)},ensure_ascii=False))
if __name__=='__main__': main()
