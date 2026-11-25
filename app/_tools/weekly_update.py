#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片素材库 · 每周自动更新编排脚本

串起完整链路：
  ① 同步飞书三个 PPT 文件夹（公募/私募/对外演讲）→ 候选区
  ② 扫描候选区 → 收件箱（sha256 去重）
  ③ phash 聚类去重 + OCR
  ④ 规则树自动打标签
  ⑤ 候选分级（排除封面/二维码/预告等噪音）
  ⑥ 自动导入 priority 高价值页 → 正式素材
  ⑦ 重新生成静态版 HTML

用法：
  /usr/bin/python3 weekly_update.py           # 完整跑一遍
  /usr/bin/python3 weekly_update.py --dry-run # 只统计不导入、不同步
"""
import sys, os, json, sqlite3, shutil, subprocess, uuid, argparse
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
os.chdir(BASE_DIR)
sys.path.insert(0, str(BASE_DIR))

DB_PATH = BASE_DIR / 'library.db'
UPLOAD_FOLDER = BASE_DIR / 'static' / 'uploads'
LOG_DIR = BASE_DIR / 'logs'
LOG_DIR.mkdir(exist_ok=True)

# source_group → 用途标签
USE_TAG_MAP = {
    'ppt_jpegs': '直播PPT',
    'private_jpegs': '直播PPT',
    'speech_jpegs': '对外演讲',
    'version_sheet_jpegs': '版本管理表',
}


def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def log(msg):
    line = f'[{datetime.now().strftime("%H:%M:%S")}] {msg}'
    print(line, flush=True)


def step_sync(dry_run):
    """① 同步飞书三个 PPT 文件夹。"""
    if dry_run:
        return {'skipped': True, 'reason': 'dry-run'}
    log('① 同步飞书 PPT 文件夹…')
    r = subprocess.run(
        [sys.executable, str(BASE_DIR / 'sync_feishu_shared.py')],
        capture_output=True, text=True, timeout=1800,
    )
    summary = {}
    try:
        summary = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        summary = {'raw_stdout': r.stdout[-2000:], 'stderr': r.stderr[-2000:]}
    if r.returncode != 0:
        summary['exit_code'] = r.returncode
        summary['stderr_tail'] = r.stderr[-2000:]
    return summary


def open_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA busy_timeout=120000')
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def step_scan():
    log('② 扫描候选区 → 收件箱…')
    from inventory import scan_library
    return scan_library()


def step_process(ocr_limit):
    log(f'③ phash 聚类 + OCR（本次 OCR 上限 {ocr_limit} 页）…')
    from processor import process_library
    return process_library(ocr_limit=ocr_limit)


def step_classify():
    log('④ 规则树自动打标签…')
    from page_taxonomy import classify_all
    return classify_all()


def step_rank():
    log('⑤ 候选分级…')
    import rank_candidates
    # 捕获其 print 的 JSON
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rank_candidates.main()
    try:
        return json.loads(buf.getvalue().strip())
    except Exception:
        return {'raw': buf.getvalue().strip()}


def ensure_tag(conn, name):
    name = name.strip()
    if not name:
        return None
    row = conn.execute('SELECT id FROM tags WHERE name=?', (name,)).fetchone()
    if row:
        return row['id']
    tid = str(uuid.uuid4())
    conn.execute('INSERT INTO tags (id,name) VALUES (?,?)', (tid, name))
    return tid


def step_import(dry_run):
    log('⑥ 自动导入 priority 高价值页 → 正式素材…')
    conn = open_db()
    rows = conn.execute(
        """SELECT * FROM inbox_items
           WHERE status='pending' AND review_tier='priority'
             AND (duplicate_asset_id IS NULL OR duplicate_asset_id='')
           ORDER BY quality_score DESC, relative_path"""
    ).fetchall()
    imported = 0
    skipped_missing = 0
    for item in rows:
        sp = (BASE_DIR / item['relative_path'])
        if not sp.is_file():
            skipped_missing += 1
            continue
        theme_tags = [r['tag_path'].split('/')[-1] for r in conn.execute(
            'SELECT tag_path FROM inbox_page_tags WHERE item_id=?', (item['id'],))]
        use_tag = USE_TAG_MAP.get(item['source_group'], '直播PPT')
        tags = [use_tag] + [t for t in theme_tags if t and t not in ('待细分',)]
        if dry_run:
            imported += 1
            continue
        asset_id = str(uuid.uuid4())
        version_id = str(uuid.uuid4())
        ext = sp.suffix.lower().lstrip('.') or 'png'
        stored = f'{asset_id}_v1.{ext}'
        shutil.copy2(sp, UPLOAD_FOLDER / stored)
        name = sp.stem
        ts = now()
        conn.execute(
            'INSERT INTO assets (id,name,description,source,created_at,updated_at) VALUES (?,?,?,?,?,?)',
            (asset_id, name, '', item['relative_path'], ts, ts))
        conn.execute(
            """INSERT INTO versions
               (id,asset_id,filename,original_name,size,ext,version_note,created_at,is_current)
               VALUES (?,?,?,?,?,?,?,?,1)""",
            (version_id, asset_id, stored, sp.name, item['size'] or 0, ext, '每周自动入库', ts))
        for t in tags:
            tid = ensure_tag(conn, t)
            if tid:
                conn.execute('INSERT OR IGNORE INTO asset_tags VALUES (?,?)', (asset_id, tid))
        conn.execute(
            "UPDATE inbox_items SET status='imported', imported_asset_id=?, updated_at=? WHERE id=?",
            (asset_id, ts, item['id']))
        imported += 1
    conn.commit()
    total_assets = conn.execute('SELECT COUNT(*) FROM assets WHERE deleted_at IS NULL').fetchone()[0]
    conn.close()
    return {'priority_candidates': len(rows), 'imported': imported,
            'skipped_missing_file': skipped_missing, 'total_assets_after': total_assets}


def step_regen(dry_run):
    log('⑦ 重新生成静态版 HTML…')
    if dry_run:
        return {'skipped': True, 'reason': 'dry-run'}
    r = subprocess.run(
        [sys.executable, str(BASE_DIR / '_tools' / '生成静态版.py')],
        capture_output=True, text=True, timeout=300,
    )
    return {'exit_code': r.returncode, 'stdout_tail': r.stdout[-500:], 'stderr_tail': r.stderr[-500:]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', help='只统计不导入、不同步')
    ap.add_argument('--ocr-limit', type=int, default=40, help='本次 OCR 页数上限')
    args = ap.parse_args()

    report = {'started_at': now(), 'dry_run': args.dry_run, 'steps': {}}
    try:
        report['steps']['sync'] = step_sync(args.dry_run)
        report['steps']['scan'] = step_scan()
        report['steps']['process'] = step_process(args.ocr_limit)
        report['steps']['classify'] = step_classify()
        report['steps']['rank'] = step_rank()
        report['steps']['import'] = step_import(args.dry_run)
        report['steps']['regen'] = step_regen(args.dry_run)
    except Exception as exc:
        report['fatal_error'] = f'{type(exc).__name__}: {exc}'
    report['finished_at'] = now()

    print('\n===== 汇总 =====')
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))

    # 写日志
    with open(LOG_DIR / 'weekly-update.log', 'a', encoding='utf-8') as f:
        f.write(json.dumps(report, ensure_ascii=False, default=str) + '\n')


if __name__ == '__main__':
    main()
