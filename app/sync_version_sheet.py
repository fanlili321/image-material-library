#!/usr/bin/env python3
"""同步“投顾&私募常用图表更新记录”中的嵌入图片。"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
UPLOAD_DIR = BASE_DIR / 'static' / 'uploads'
OUTPUT_DIR = BASE_DIR / 'version_sheet_jpegs'
MANIFEST_PATH = OUTPUT_DIR / 'manifest.json'
LARK_CLI = str(Path(os.environ.get('LARK_CLI') or shutil.which('lark-cli') or Path.home() / '.npm-global/bin/lark-cli'))
SHEET_URL = 'https://epndqwwg0a.feishu.cn/sheets/RagSsP5UfhRT7Kt5xJZcoQTXn9f'
SHEETS = (
    ('72badd', '投顾&通用', 'A1:V211'),
    ('THhBYK', '私募', 'A1:T200'),
)
ENV = {
    **os.environ,
    'LARK_CLI_NO_PROXY': '1',
    'LARKSUITE_CLI_NO_UPDATE_NOTIFIER': '1',
    'LARKSUITE_CLI_NO_SKILLS_NOTIFIER': '1',
}


def timestamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def safe_name(value):
    return re.sub(r'[/:\0]', '_', value).strip() or 'unknown'


def project_key(value):
    """Fold known title variants onto the library's canonical asset name."""
    return value.strip().replace('建信中证500指数增强', '建信中证500增强')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def run_json(args, cwd=None, timeout=120):
    result = subprocess.run(
        [LARK_CLI, *args],
        cwd=str(cwd or BASE_DIR),
        env=ENV,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or '飞书命令失败')[-500:])
    payload = json.loads(result.stdout)
    if payload.get('ok') is False:
        raise RuntimeError(str(payload.get('error', payload))[-500:])
    return payload


def read_sheet(sheet_id, cell_range):
    payload = run_json([
        'sheets', '+cells-get',
        '--url', SHEET_URL,
        '--sheet-id', sheet_id,
        '--range', cell_range,
        '--include', 'value,formula,comment',
    ])
    ranges = payload.get('data', {}).get('ranges', [])
    return ranges[0] if ranges else {'cells': [], 'row_indices': []}


def download_image(token, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    run_json([
        'api', 'GET',
        f'/open-apis/drive/v1/medias/{token}/download',
        '--output', target.name,
    ], cwd=target.parent)
    if not target.is_file():
        raise RuntimeError(f'图片下载后不存在：{target}')


def image_tokens(cell):
    return [
        item.get('image_token')
        for item in cell.get('rich_text', [])
        if item.get('type') == 'embed-image' and item.get('image_token')
    ]


def value_at(row, index):
    if index >= len(row):
        return ''
    return str(row[index].get('value', '') or '').strip()


def ensure_tag(conn, asset_id, tag_name):
    existing = conn.execute('SELECT id FROM tags WHERE name=?', (tag_name,)).fetchone()
    tag_id = existing[0] if existing else str(uuid.uuid4())
    if not existing:
        conn.execute('INSERT INTO tags (id,name) VALUES (?,?)', (tag_id, tag_name))
    conn.execute('INSERT OR IGNORE INTO asset_tags VALUES (?,?)', (asset_id, tag_id))


def current_hashes(conn):
    result = {}
    rows = conn.execute(
        'SELECT asset_id,filename FROM versions WHERE is_current=1'
    ).fetchall()
    for asset_id, filename in rows:
        path = UPLOAD_DIR / filename
        if path.is_file():
            result[asset_id] = sha256(path)
    return result


def import_current_images(rows):
    latest_by_project = {}
    for record in rows:
        if record['project'] and record['images']:
            latest_by_project[record['project']] = record
    rows = list(latest_by_project.values())
    conn = sqlite3.connect(DB_PATH)
    hashes = current_hashes(conn)
    created_assets = added_versions = duplicate_images = 0
    for record in rows:
        if not record['project'] or not record['images']:
            continue
        latest = Path(record['images'][-1])
        digest = sha256(latest)
        candidates = conn.execute(
            'SELECT id,name FROM assets WHERE deleted_at IS NULL'
        ).fetchall()
        matched = next(
            ((row[0], row[1]) for row in candidates
             if project_key(row[1]) == project_key(record['project'])),
            None,
        )
        asset_id = matched[0] if matched else ''
        if matched and matched[1] != record['project']:
            duplicate_images += 1
            continue
        if not asset_id and digest in hashes.values():
            duplicate_images += 1
            continue
        if asset_id and hashes.get(asset_id) == digest:
            duplicate_images += 1
            continue
        ts = timestamp()
        if not asset_id:
            asset_id = str(uuid.uuid4())
            conn.execute(
                '''INSERT INTO assets
                   (id,name,description,source,link,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?)''',
                (
                    asset_id,
                    record['project'],
                    record['reason'],
                    f"版本管理表「{record['sheet_name']}」第{record['row_no']}行",
                    SHEET_URL,
                    ts,
                    ts,
                ),
            )
            created_assets += 1
        else:
            conn.execute('UPDATE versions SET is_current=0 WHERE asset_id=?', (asset_id,))
            conn.execute(
                '''UPDATE assets
                   SET description=?,source=?,link=?,updated_at=?
                   WHERE id=?''',
                (
                    record['reason'],
                    f"版本管理表「{record['sheet_name']}」第{record['row_no']}行",
                    SHEET_URL,
                    ts,
                    asset_id,
                ),
            )
            added_versions += 1
        version_no = conn.execute(
            'SELECT COUNT(*) FROM versions WHERE asset_id=?', (asset_id,)
        ).fetchone()[0] + 1
        ext = latest.suffix.lower().lstrip('.') or 'png'
        stored = f'{asset_id}_v{version_no}.{ext}'
        shutil.copy2(latest, UPLOAD_DIR / stored)
        conn.execute(
            '''INSERT INTO versions
               (id,asset_id,filename,original_name,size,ext,version_note,created_at,is_current)
               VALUES (?,?,?,?,?,?,?,?,1)''',
            (
                str(uuid.uuid4()),
                asset_id,
                stored,
                latest.name,
                latest.stat().st_size,
                ext,
                f"版本管理表更新：{record['date']} {record['reason']}".strip(),
                ts,
            ),
        )
        for tag in ('版本管理表', '图片素材'):
            ensure_tag(conn, asset_id, tag)
        for tag in re.split(r'[、,，]', record['keywords']):
            if tag.strip():
                ensure_tag(conn, asset_id, tag.strip())
        hashes[asset_id] = digest
    conn.commit()
    conn.close()
    return created_assets, added_versions, duplicate_images


def main():
    manifest = {}
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    seen = manifest.setdefault('images', {})
    records = []
    downloaded = existing = 0

    for sheet_id, sheet_name, cell_range in SHEETS:
        data = read_sheet(sheet_id, cell_range)
        for row_no, row in zip(data.get('row_indices', []), data.get('cells', [])):
            if row_no == 1:
                continue
            project = value_at(row, 0)
            tokens = []
            for cell in row:
                tokens.extend(image_tokens(cell))
            if not tokens:
                continue
            row_dir = OUTPUT_DIR / safe_name(sheet_name) / f'row_{row_no}'
            images = []
            for index, token in enumerate(tokens, start=1):
                target = row_dir / f'image_{index:03d}.png'
                if seen.get(token) and target.is_file():
                    existing += 1
                else:
                    download_image(token, target)
                    seen[token] = {
                        'sheet_id': sheet_id,
                        'sheet_name': sheet_name,
                        'row': row_no,
                        'path': str(target.relative_to(BASE_DIR)),
                    }
                    downloaded += 1
                images.append(str(target))
            record = {
                'sheet_id': sheet_id,
                'sheet_name': sheet_name,
                'row_no': row_no,
                'project': project,
                'keywords': value_at(row, 1),
                'date': value_at(row, 4),
                'reason': value_at(row, 5),
                'source_file': value_at(row, 6),
                'author': value_at(row, 7),
                'images': images,
            }
            row_dir.mkdir(parents=True, exist_ok=True)
            (row_dir / 'row.json').write_text(
                json.dumps(record, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
            records.append(record)
            MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            MANIFEST_PATH.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )

    created, versions, duplicates = import_current_images(records)
    print(json.dumps({
        'rows_with_images': len(records),
        'downloaded': downloaded,
        'existing': existing,
        'created_assets': created,
        'added_versions': versions,
        'duplicate_current_images': duplicates,
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
