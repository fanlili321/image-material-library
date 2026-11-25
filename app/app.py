import json
import os
import re
import sqlite3
import uuid
import shutil
import subprocess
import sys
import threading
from search_index import clean_text, ensure_columns, rebuild_index, score_row
from datetime import datetime
from pathlib import Path
from flask import Flask, request, jsonify, render_template, send_from_directory, abort

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
DB_PATH = os.path.join(BASE_DIR, 'library.db')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif', 'svg'}
UPDATE_JOB = {
    'running': False,
    'stage': '',
    'started_at': '',
    'finished_at': '',
    'result': None,
}

# Search aliases are intentionally small and auditable.  Each group is folded
# onto its first value so different team naming habits still find one asset.
SEARCH_SYNONYM_GROUPS = (
    ('指数增强', '指增'),
    ('建信中证500增强', '建信中证500指数增强'),
    ('沪深300', 'hs300'),
    ('中证500', 'zz500'),
    ('投资顾问', '投顾'),
    ('投顾服务费', '投顾费'),
    ('私募基金', '私募'),
    ('超额收益率', '超额收益'),
)


def daily_backup():
    if not os.path.isfile(DB_PATH):
        return None
    backup_dir = os.path.join(BASE_DIR, 'backups', 'auto')
    os.makedirs(backup_dir, exist_ok=True)
    backup_path = os.path.join(backup_dir, f"library-{datetime.now().strftime('%Y%m%d')}.db")
    if os.path.exists(backup_path):
        return backup_path
    source = sqlite3.connect(DB_PATH)
    destination = sqlite3.connect(backup_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return backup_path


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            source TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS versions (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            size INTEGER NOT NULL,
            ext TEXT NOT NULL,
            version_note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            is_current INTEGER DEFAULT 1,
            FOREIGN KEY(asset_id) REFERENCES assets(id)
        );
        CREATE TABLE IF NOT EXISTS tags (
            id TEXT PRIMARY KEY,
            name TEXT UNIQUE NOT NULL
        );
        CREATE TABLE IF NOT EXISTS asset_tags (
            asset_id TEXT NOT NULL,
            tag_id TEXT NOT NULL,
            PRIMARY KEY(asset_id, tag_id)
        );
        CREATE TABLE IF NOT EXISTS inbox_items (
            id TEXT PRIMARY KEY,
            relative_path TEXT UNIQUE NOT NULL,
            source_group TEXT NOT NULL,
            filename TEXT NOT NULL,
            size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            duplicate_asset_id TEXT DEFAULT NULL,
            duplicate_inbox_id TEXT DEFAULT NULL,
            imported_asset_id TEXT DEFAULT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_inbox_status ON inbox_items(status);
        CREATE INDEX IF NOT EXISTS idx_inbox_sha256 ON inbox_items(sha256);
        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            detail TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS similarity_reviews (
            group_id TEXT PRIMARY KEY,
            relation TEXT NOT NULL,
            note TEXT DEFAULT '',
            reviewed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inbox_exception_reviews (
            item_id TEXT NOT NULL,
            exception_type TEXT NOT NULL,
            resolution TEXT NOT NULL,
            note TEXT DEFAULT '',
            reviewed_at TEXT NOT NULL,
            PRIMARY KEY(item_id, exception_type)
        );
    ''')
    asset_columns = {row['name'] for row in conn.execute('PRAGMA table_info(assets)')}
    for column, definition in {
        'deleted_at': 'TEXT DEFAULT NULL',
        'delete_reason': "TEXT DEFAULT ''",
    }.items():
        if column not in asset_columns:
            conn.execute(f'ALTER TABLE assets ADD COLUMN {column} {definition}')
    inbox_columns = {row['name'] for row in conn.execute('PRAGMA table_info(inbox_items)')}
    for column, definition in {
        'phash': 'TEXT DEFAULT NULL',
        'similarity_group': 'TEXT DEFAULT NULL',
        'similarity_distance': 'INTEGER DEFAULT NULL',
        'similarity_confidence': "TEXT DEFAULT NULL",
        'ocr_text': "TEXT DEFAULT ''",
        'processed_at': 'TEXT DEFAULT NULL',
        'quality_score': 'INTEGER DEFAULT NULL',
        'review_tier': "TEXT DEFAULT ''",
        'tier_reason': "TEXT DEFAULT ''",
        'deck_key': "TEXT DEFAULT ''",
        'deck_title': "TEXT DEFAULT ''",
        'episode_label': "TEXT DEFAULT ''",
        'page_number': 'INTEGER DEFAULT NULL',
        'page_count': 'INTEGER DEFAULT NULL',
        'search_text': "TEXT DEFAULT ''",
        'search_excluded': 'INTEGER DEFAULT 0',
        'exclusion_reason': "TEXT DEFAULT ''",
        'ocr_status': "TEXT DEFAULT ''",
    }.items():
        if column not in inbox_columns:
            conn.execute(f'ALTER TABLE inbox_items ADD COLUMN {column} {definition}')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_inbox_similarity ON inbox_items(similarity_group)')
    ensure_columns(conn)
    conn.commit()
    conn.close()


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def normalize_search_text(value):
    value = (value or '').lower()
    # Ignore common punctuation and spacing differences in Chinese titles.
    value = re.sub(r'[\s·•・_\-/－—–（）()\[\]【】:：,，.。、]+', '', value)
    for canonical, *aliases in SEARCH_SYNONYM_GROUPS:
        for alias in sorted(aliases, key=len, reverse=True):
            value = value.replace(alias.lower(), canonical.lower())
    return value


def search_score(row, terms):
    fields = {
        'name': normalize_search_text(row['name']),
        'tags': normalize_search_text(row['tag_str']),
        'description': normalize_search_text(row['description']),
        'source': normalize_search_text(row['source']),
        'ocr': normalize_search_text(row['ocr_text']),
    }
    normalized_terms = [normalize_search_text(term) for term in terms]
    if not all(any(term in text for text in fields.values()) for term in normalized_terms):
        return None
    score = 0
    for term in normalized_terms:
        if fields['name'] == term:
            score += 100
        elif term in fields['name']:
            score += 50
        if term in fields['tags']:
            score += 25
        if term in fields['description']:
            score += 12
        if term in fields['source']:
            score += 8
        if term in fields['ocr']:
            score += 5
    return score


def get_asset_detail(conn, asset_id):
    asset = conn.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
    if not asset:
        return None
    versions = conn.execute(
        'SELECT * FROM versions WHERE asset_id=? ORDER BY created_at DESC', (asset_id,)
    ).fetchall()
    tags = conn.execute(
        'SELECT t.name FROM tags t JOIN asset_tags at ON t.id=at.tag_id WHERE at.asset_id=?',
        (asset_id,)
    ).fetchall()
    current = next((v for v in versions if v['is_current']), versions[0] if versions else None)
    return {
        'id': asset['id'],
        'name': asset['name'],
        'description': asset['description'],
        'source': asset['source'] if 'source' in asset.keys() else '',
        'link': asset['link'] if 'link' in asset.keys() else '',
        'needs_update': asset['needs_update'] if 'needs_update' in asset.keys() else 0,
        'remote_mtime': asset['remote_mtime'] if 'remote_mtime' in asset.keys() else '',
        'created_at': asset['created_at'],
        'updated_at': asset['updated_at'],
        'tags': [t['name'] for t in tags],
        'current_version': dict(current) if current else None,
        'versions': [dict(v) for v in versions],
        'version_count': len(versions),
    }


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/health')
def health():
    conn = get_db()
    asset_count = conn.execute('SELECT COUNT(*) FROM assets WHERE deleted_at IS NULL').fetchone()[0]
    recycled_count = conn.execute('SELECT COUNT(*) FROM assets WHERE deleted_at IS NOT NULL').fetchone()[0]
    inbox_count = conn.execute('SELECT COUNT(*) FROM inbox_items').fetchone()[0]
    conn.close()
    return jsonify({
        'ok': True, 'assets': asset_count, 'recycled': recycled_count, 'inbox': inbox_count
    })


@app.route('/api/ocr-progress')
def ocr_progress():
    conn = get_db()
    condition = """source_group IN ('ppt_jpegs','private_jpegs','speech_jpegs')
                   AND status<>'missing' AND COALESCE(search_excluded,0)=0"""
    total = conn.execute(f'SELECT COUNT(*) FROM inbox_items WHERE {condition}').fetchone()[0]
    completed = conn.execute(
        f"SELECT COUNT(*) FROM inbox_items WHERE {condition} AND COALESCE(ocr_status,'')='completed'"
    ).fetchone()[0]
    conn.close()
    pid_path = os.path.join(BASE_DIR, 'logs', 'ocr-search-index.pid')
    running = False
    try:
        int(Path(pid_path).read_text().strip())
        running = completed < total
    except (OSError, ValueError):
        pass
    return jsonify({
        'total': total, 'completed': completed, 'remaining': max(0, total-completed),
        'percent': round(completed / total * 100, 1) if total else 100,
        'running': running,
    })


@app.route('/workbench')
def workbench():
    return render_template('workbench.html')


@app.route('/recycle')
def recycle_bin():
    return render_template('recycle.html')


@app.route('/quality')
def quality_center():
    return render_template('quality.html')


@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')


@app.route('/api/dashboard')
def dashboard_data():
    conn = get_db()
    status_rows = conn.execute(
        'SELECT status,COUNT(*) count FROM inbox_items GROUP BY status'
    ).fetchall()
    confidence_rows = conn.execute('''
        SELECT similarity_confidence,COUNT(DISTINCT similarity_group) count
        FROM inbox_items WHERE similarity_group IS NOT NULL
        GROUP BY similarity_confidence
    ''').fetchall()
    relation_rows = conn.execute(
        'SELECT relation,COUNT(*) count FROM similarity_reviews GROUP BY relation'
    ).fetchall()
    active_groups = conn.execute('''
        SELECT COUNT(*) FROM (
            SELECT similarity_group FROM inbox_items
            WHERE similarity_group IS NOT NULL AND status IN ('pending','skipped')
            GROUP BY similarity_group HAVING COUNT(*) > 1
        )
    ''').fetchone()[0]
    reviewed_groups = conn.execute('''
        SELECT COUNT(*) FROM similarity_reviews r
        WHERE EXISTS (
            SELECT 1 FROM inbox_items i
            WHERE i.similarity_group=r.group_id AND i.status IN ('pending','skipped')
        )
    ''').fetchone()[0]
    summary = {
        'assets': conn.execute(
            'SELECT COUNT(*) FROM assets WHERE deleted_at IS NULL'
        ).fetchone()[0],
        'versions': conn.execute('SELECT COUNT(*) FROM versions').fetchone()[0],
        'tags': conn.execute('SELECT COUNT(*) FROM tags').fetchone()[0],
        'inbox': conn.execute('SELECT COUNT(*) FROM inbox_items').fetchone()[0],
        'active_groups': active_groups,
        'reviewed_groups': reviewed_groups,
    }
    recent = conn.execute('''
        SELECT a.id,a.name,a.source,a.updated_at,COUNT(v.id) version_count
        FROM assets a LEFT JOIN versions v ON v.asset_id=a.id
        WHERE a.deleted_at IS NULL
        GROUP BY a.id ORDER BY a.updated_at DESC LIMIT 8
    ''').fetchall()
    conn.close()
    return jsonify({
        'summary': summary,
        'statuses': {row['status']: row['count'] for row in status_rows},
        'confidences': {
            (row['similarity_confidence'] or 'unknown'): row['count']
            for row in confidence_rows
        },
        'relations': {row['relation']: row['count'] for row in relation_rows},
        'recent_assets': [dict(row) for row in recent],
    })


@app.route('/api/assets')
def list_assets():
    search = request.args.get('q', '').strip()
    tag = request.args.get('tag', '').strip()
    conn = get_db()

    if tag:
        # 取该标签本身 + 所有直接子标签的 id，实现父类点击包含子类资产
        tag_row = conn.execute("SELECT id FROM tags WHERE name=?", (tag,)).fetchone()
        if tag_row:
            tag_ids = [tag_row[0]]
            children = conn.execute(
                "SELECT id FROM tags WHERE parent_id=?", (tag_row[0],)
            ).fetchall()
            tag_ids.extend(c[0] for c in children)
            placeholders = ','.join('?' * len(tag_ids))
            rows = conn.execute(f'''
                SELECT DISTINCT a.id FROM assets a
                JOIN asset_tags at ON a.id=at.asset_id
                WHERE at.tag_id IN ({placeholders}) AND a.deleted_at IS NULL
                ORDER BY a.updated_at DESC
            ''', tag_ids).fetchall()
        else:
            rows = []
    elif search:
        # 多关键词 AND 匹配；同义词归一后按名称、标签、说明、来源、OCR 排序。
        terms = [t.strip() for t in search.split() if t.strip()] or [search]
        all_rows = conn.execute('''
            SELECT a.id,
                   a.name, COALESCE(a.source,'') AS source,
                   COALESCE(a.description,'') AS description,
                   COALESCE(GROUP_CONCAT(DISTINCT t.name), '') AS tag_str,
                   COALESCE((
                       SELECT GROUP_CONCAT(i.ocr_text, ' ')
                       FROM inbox_items i
                       WHERE (i.imported_asset_id=a.id OR i.duplicate_asset_id=a.id)
                         AND TRIM(COALESCE(i.ocr_text,''))<>''
                   ), '') AS ocr_text,
                   a.updated_at
            FROM assets a
            LEFT JOIN asset_tags at ON a.id=at.asset_id
            LEFT JOIN tags t ON t.id=at.tag_id
            WHERE a.deleted_at IS NULL
            GROUP BY a.id
        ''').fetchall()
        matched = []
        for row in all_rows:
            score = search_score(row, terms)
            if score is not None:
                matched.append((score, row['updated_at'], row['id']))
        matched.sort(key=lambda item: (item[0], item[1]), reverse=True)
        rows = [{'id': item[2]} for item in matched]
    else:
        rows = conn.execute(
            'SELECT id FROM assets WHERE deleted_at IS NULL ORDER BY updated_at DESC'
        ).fetchall()

    assets = []
    for row in rows:
        detail = get_asset_detail(conn, row['id'])
        if detail:
            assets.append(detail)
    conn.close()
    return jsonify(assets)


@app.route('/api/ppt-search')
def search_historical_ppt_pages():
    """Search all retained PPT pages, including pages not manually catalogued."""
    search = request.args.get('q', '').strip()
    tag_path = request.args.get('tag', '').strip()
    if not search and not tag_path:
        return jsonify({'items': [], 'total': 0})
    conn = get_db()
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(inbox_items)')}
    if 'deck_title' not in columns:
        rebuild_index(conn)
    candidate_clauses = []
    candidate_params = []
    for raw_term in search.split():
        chars = list(dict.fromkeys(clean_text(raw_term)))[:8]
        if chars:
            candidate_clauses.append('(' + ' OR '.join(
                "(COALESCE(i.search_text,'') LIKE ? OR COALESCE(i.ocr_text,'') LIKE ?)" for _ in chars
            ) + ')')
            for char in chars:
                candidate_params.extend((f'%{char}%', f'%{char}%'))
    candidate_where = (' AND ' + ' AND '.join(candidate_clauses)) if candidate_clauses else ''
    tag_clause = ''
    if tag_path:
        tag_clause = """AND EXISTS (SELECT 1 FROM inbox_page_tags ipt
            WHERE ipt.item_id=i.id AND (ipt.tag_path=? OR ipt.tag_path LIKE ?))"""
        candidate_params.extend((tag_path, tag_path + '/%'))
    rows = conn.execute(f'''
        SELECT i.id,i.filename,i.relative_path,i.source_group,i.updated_at,
               COALESCE(i.ocr_text,'') ocr_text,COALESCE(i.deck_title,'') deck_title,
               COALESCE(i.episode_label,'') episode_label,i.page_number,i.page_count
        FROM inbox_items i
        WHERE i.source_group IN ('ppt_jpegs','private_jpegs','speech_jpegs')
          AND i.status<>'missing' AND COALESCE(i.search_excluded,0)=0
          {candidate_where}
          {tag_clause}
    ''', candidate_params).fetchall()
    taxonomy_evidence = {}
    if tag_path and rows:
        evidence_rows = conn.execute('''
            SELECT ipt.item_id,GROUP_CONCAT(DISTINCT ipt.matched_keyword) evidence
            FROM inbox_page_tags ipt
            WHERE (ipt.tag_path=? OR ipt.tag_path LIKE ?)
              AND TRIM(COALESCE(ipt.matched_keyword,''))<>''
            GROUP BY ipt.item_id
        ''', [tag_path, tag_path + '/%']).fetchall()
        taxonomy_evidence = {row['item_id']: row['evidence'] for row in evidence_rows}
    conn.close()
    # Some speech folders contain both generic page_XXX renders and named-deck
    # renders of the same page. Prefer the named-deck occurrence.
    named_occurrences = {
        (str(Path(row['relative_path']).parent), row['page_number'])
        for row in rows if row['page_number'] is not None
        and not re.match(r'^page[_-]?\d+', row['filename'], re.I)
    }
    rows = [row for row in rows if not (
        re.match(r'^page[_-]?\d+', row['filename'], re.I)
        and (str(Path(row['relative_path']).parent), row['page_number']) in named_occurrences
    )]
    ranked = []
    for row in rows:
        score = score_row(row, search) if search else 0
        if score is not None:
            item = dict(row)
            item['search_score'] = score
            item['taxonomy_evidence'] = taxonomy_evidence.get(row['id'], '')
            ranked.append(item)
    ranked.sort(key=lambda item: (-item['search_score'], -(item['page_number'] or 0), item['relative_path']))
    return jsonify({'items': ranked[:300], 'total': len(ranked), 'query': search})


@app.route('/api/page-taxonomy')
def page_taxonomy_tree():
    conn = get_db()
    rows = conn.execute('''SELECT t.path,t.label,t.parent_path,t.depth,
        (SELECT COUNT(DISTINCT p.item_id) FROM inbox_page_tags p
         WHERE p.tag_path=t.path OR p.tag_path LIKE t.path||'/%') count
        FROM page_taxonomy t ORDER BY t.path''').fetchall()
    conn.close()
    nodes = {row['path']: {**dict(row), 'children': []} for row in rows}
    roots = []
    for node in nodes.values():
        parent = nodes.get(node['parent_path'])
        (parent['children'] if parent else roots).append(node)
    return jsonify({'tree': roots})


@app.route('/api/assets', methods=['POST'])
def upload_asset():
    if 'file' not in request.files:
        return jsonify({'error': '没有文件'}), 400
    file = request.files['file']
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    source = request.form.get('source', '').strip()
    tags_raw = request.form.get('tags', '').strip()
    version_note = request.form.get('version_note', '').strip()

    if not file or not allowed_file(file.filename):
        return jsonify({'error': '不支持的文件格式'}), 400
    if not name:
        name = os.path.splitext(file.filename)[0]

    ext = file.filename.rsplit('.', 1)[1].lower()
    asset_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    filename = f'{asset_id}_v1.{ext}'
    save_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(save_path)
    size = os.path.getsize(save_path)
    ts = now()

    conn = get_db()
    conn.execute(
        'INSERT INTO assets (id,name,description,source,created_at,updated_at) VALUES (?,?,?,?,?,?)',
        (asset_id, name, description, source, ts, ts)
    )
    conn.execute('INSERT INTO versions VALUES (?,?,?,?,?,?,?,?,?)',
                 (version_id, asset_id, filename, file.filename, size, ext, version_note, ts, 1))

    tag_names = [t.strip() for t in tags_raw.split(',') if t.strip()]
    for tag_name in tag_names:
        existing = conn.execute('SELECT id FROM tags WHERE name=?', (tag_name,)).fetchone()
        if existing:
            tag_id = existing['id']
        else:
            tag_id = str(uuid.uuid4())
            conn.execute('INSERT INTO tags (id,name) VALUES (?,?)', (tag_id, tag_name))
        conn.execute('INSERT OR IGNORE INTO asset_tags VALUES (?,?)', (asset_id, tag_id))

    conn.commit()
    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail), 201


@app.route('/api/assets/<asset_id>/version', methods=['POST'])
def add_version(asset_id):
    if 'file' not in request.files:
        return jsonify({'error': '没有文件'}), 400
    file = request.files['file']
    version_note = request.form.get('version_note', '').strip()

    if not file or not allowed_file(file.filename):
        return jsonify({'error': '不支持的文件格式'}), 400

    conn = get_db()
    asset = conn.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
    if not asset:
        conn.close()
        return jsonify({'error': '素材不存在'}), 404

    version_count = conn.execute('SELECT COUNT(*) as c FROM versions WHERE asset_id=?', (asset_id,)).fetchone()['c']
    ext = file.filename.rsplit('.', 1)[1].lower()
    version_id = str(uuid.uuid4())
    filename = f'{asset_id}_v{version_count + 1}.{ext}'
    save_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(save_path)
    size = os.path.getsize(save_path)
    ts = now()

    conn.execute('UPDATE versions SET is_current=0 WHERE asset_id=?', (asset_id,))
    conn.execute('INSERT INTO versions VALUES (?,?,?,?,?,?,?,?,?)',
                 (version_id, asset_id, filename, file.filename, size, ext, version_note, ts, 1))
    conn.execute('UPDATE assets SET updated_at=? WHERE id=?', (ts, asset_id))
    conn.commit()
    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail)


@app.route('/api/assets/<asset_id>', methods=['PUT'])
def update_asset(asset_id):
    data = request.get_json()
    conn = get_db()
    asset = conn.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
    if not asset:
        conn.close()
        return jsonify({'error': '素材不存在'}), 404

    name = data.get('name', asset['name'])
    description = data.get('description', asset['description'])
    source = data.get('source', asset['source'] if 'source' in asset.keys() else '')
    link = data.get('link', asset['link'] if 'link' in asset.keys() else '')
    ts = now()
    conn.execute(
        'UPDATE assets SET name=?,description=?,source=?,link=?,updated_at=? WHERE id=?',
        (name, description, source, link, ts, asset_id)
    )

    if 'tags' in data:
        conn.execute('DELETE FROM asset_tags WHERE asset_id=?', (asset_id,))
        for tag_name in data['tags']:
            tag_name = tag_name.strip()
            if not tag_name:
                continue
            existing = conn.execute('SELECT id FROM tags WHERE name=?', (tag_name,)).fetchone()
            if existing:
                tag_id = existing['id']
            else:
                tag_id = str(uuid.uuid4())
                conn.execute('INSERT INTO tags (id,name) VALUES (?,?)', (tag_id, tag_name))
            conn.execute('INSERT OR IGNORE INTO asset_tags VALUES (?,?)', (asset_id, tag_id))

    conn.commit()
    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail)


@app.route('/api/assets/<asset_id>', methods=['DELETE'])
def delete_asset(asset_id):
    conn = get_db()
    asset = conn.execute(
        'SELECT id,name FROM assets WHERE id=? AND deleted_at IS NULL', (asset_id,)
    ).fetchone()
    if not asset:
        conn.close()
        return jsonify({'error': '素材不存在或已在回收站'}), 404
    ts = now()
    conn.execute(
        "UPDATE assets SET deleted_at=?,delete_reason='用户移至回收站',updated_at=? WHERE id=?",
        (ts, ts, asset_id)
    )
    conn.execute(
        'INSERT INTO audit_log VALUES (?,?,?,?,?,?)',
        (str(uuid.uuid4()), 'recycle', 'asset', asset_id, asset['name'], ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'recycled': True})


@app.route('/api/recycle')
def list_recycled_assets():
    conn = get_db()
    rows = conn.execute(
        'SELECT id,deleted_at,delete_reason FROM assets WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC'
    ).fetchall()
    assets = []
    for row in rows:
        detail = get_asset_detail(conn, row['id'])
        if detail:
            detail['deleted_at'] = row['deleted_at']
            detail['delete_reason'] = row['delete_reason']
            assets.append(detail)
    conn.close()
    return jsonify(assets)


@app.route('/api/recycle/<asset_id>/restore', methods=['POST'])
def restore_recycled_asset(asset_id):
    conn = get_db()
    asset = conn.execute(
        'SELECT id,name FROM assets WHERE id=? AND deleted_at IS NOT NULL', (asset_id,)
    ).fetchone()
    if not asset:
        conn.close()
        return jsonify({'error': '回收站中没有该素材'}), 404
    ts = now()
    conn.execute(
        "UPDATE assets SET deleted_at=NULL,delete_reason='',updated_at=? WHERE id=?",
        (ts, asset_id)
    )
    conn.execute(
        'INSERT INTO audit_log VALUES (?,?,?,?,?,?)',
        (str(uuid.uuid4()), 'restore', 'asset', asset_id, asset['name'], ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/quality/stats')
def quality_stats():
    conn = get_db()
    queries = {
        'active_assets': "SELECT COUNT(*) FROM assets WHERE deleted_at IS NULL",
        'missing_source': """SELECT COUNT(*) FROM assets
            WHERE deleted_at IS NULL AND TRIM(COALESCE(source,''))=''""",
        'missing_link': """SELECT COUNT(*) FROM assets
            WHERE deleted_at IS NULL AND TRIM(COALESCE(link,''))=''""",
        'missing_description': """SELECT COUNT(*) FROM assets
            WHERE deleted_at IS NULL AND TRIM(COALESCE(description,''))=''""",
        'duplicate_name_assets': """SELECT COUNT(*) FROM assets a
            WHERE a.deleted_at IS NULL AND EXISTS (
                SELECT 1 FROM assets b
                WHERE b.deleted_at IS NULL AND b.name=a.name AND b.id<>a.id
            )""",
        'unused_tags': """SELECT COUNT(*) FROM tags t WHERE NOT EXISTS (
            SELECT 1 FROM asset_tags at
            JOIN assets a ON a.id=at.asset_id AND a.deleted_at IS NULL
            WHERE at.tag_id=t.id
        ) AND NOT EXISTS (
            SELECT 1 FROM tags child
            JOIN asset_tags at ON at.tag_id=child.id
            JOIN assets a ON a.id=at.asset_id AND a.deleted_at IS NULL
            WHERE child.parent_id=t.id
        )""",
    }
    result = {name: conn.execute(sql).fetchone()[0] for name, sql in queries.items()}
    result['unused_tag_names'] = [
        row['name'] for row in conn.execute('''
            SELECT t.name FROM tags t WHERE NOT EXISTS (
                SELECT 1 FROM asset_tags at
                JOIN assets a ON a.id=at.asset_id AND a.deleted_at IS NULL
                WHERE at.tag_id=t.id
            ) AND NOT EXISTS (
                SELECT 1 FROM tags child
                JOIN asset_tags at ON at.tag_id=child.id
                JOIN assets a ON a.id=at.asset_id AND a.deleted_at IS NULL
                WHERE child.parent_id=t.id
            ) ORDER BY t.name
        ''').fetchall()
    ]
    conn.close()
    return jsonify(result)


@app.route('/api/quality/assets')
def quality_assets():
    issue = request.args.get('issue', 'missing_source').strip()
    limit = min(max(request.args.get('limit', 100, type=int), 1), 200)
    conditions = {
        'missing_source': "TRIM(COALESCE(a.source,''))=''",
        'missing_link': "TRIM(COALESCE(a.link,''))=''",
        'missing_description': "TRIM(COALESCE(a.description,''))=''",
        'duplicate_names': """EXISTS (
            SELECT 1 FROM assets b
            WHERE b.deleted_at IS NULL AND b.name=a.name AND b.id<>a.id
        )""",
    }
    condition = conditions.get(issue)
    if not condition:
        return jsonify({'error': '不支持的问题类型'}), 400
    order = 'a.name,a.updated_at DESC' if issue == 'duplicate_names' else 'a.updated_at DESC'
    conn = get_db()
    rows = conn.execute(f'''
        SELECT a.id FROM assets a
        WHERE a.deleted_at IS NULL AND {condition}
        ORDER BY {order} LIMIT ?
    ''', (limit,)).fetchall()
    assets = [get_asset_detail(conn, row['id']) for row in rows]
    conn.close()
    return jsonify([asset for asset in assets if asset])


@app.route('/api/tags')
def list_tags():
    conn = get_db()
    # 所有标签及各自的直接资产数
    all_tags = conn.execute('''
        SELECT t.id, t.name, t.parent_id, COUNT(DISTINCT a.id) as count
        FROM tags t
        LEFT JOIN asset_tags at ON t.id=at.tag_id
        LEFT JOIN assets a ON a.id=at.asset_id AND a.deleted_at IS NULL
        GROUP BY t.id
    ''').fetchall()
    conn.close()

    tag_map = {r['id']: dict(r) for r in all_tags}

    # 父类的 count = 自身 + 所有子标签之和
    for t in tag_map.values():
        if t['parent_id'] is None and t['name'] in ('指数', '组合', '钉大个人', '其他'):
            children = [v for v in tag_map.values() if v['parent_id'] == t['id']]
            t['_child_count'] = sum(c['count'] for c in children)
        else:
            t['_child_count'] = 0

    # 构建树：一级分类 → 子标签 → 其余未分类
    categories = [v for v in tag_map.values()
                  if v['parent_id'] is None and v['name'] in ('指数', '组合', '钉大个人', '其他')]
    cat_order = ['指数', '组合', '钉大个人', '其他']
    categories.sort(key=lambda x: cat_order.index(x['name']) if x['name'] in cat_order else 99)

    tree = []
    for cat in categories:
        children = sorted(
            [v for v in tag_map.values() if v['parent_id'] == cat['id']],
            key=lambda x: -x['count']
        )
        tree.append({
            'name': cat['name'],
            'count': cat['_child_count'],
            'children': [{'name': c['name'], 'count': c['count']} for c in children if c['count'] > 0],
        })

    # 未分类标签（没有 parent_id 且不是4个父类）
    others = sorted(
        [v for v in tag_map.values()
         if v['parent_id'] is None and v['name'] not in ('指数', '组合', '钉大个人', '其他')
         and v['count'] > 0],
        key=lambda x: -x['count']
    )

    return jsonify({'tree': tree, 'flat': [{'name': o['name'], 'count': o['count']} for o in others]})


@app.route('/api/assets/<asset_id>/versions/<version_id>/restore', methods=['POST'])
def restore_version(asset_id, version_id):
    conn = get_db()
    conn.execute('UPDATE versions SET is_current=0 WHERE asset_id=?', (asset_id,))
    conn.execute('UPDATE versions SET is_current=1 WHERE id=? AND asset_id=?', (version_id, asset_id))
    conn.execute('UPDATE assets SET updated_at=? WHERE id=?', (now(), asset_id))
    conn.commit()
    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail)


@app.route('/api/assets/<asset_id>/sync', methods=['POST'])
def sync_asset(asset_id):
    """从飞书重新下载最新版JPEG，作为新版本入库"""
    import pickle, subprocess, re
    from pathlib import Path

    LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
    JPEGDIR = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/ppt_jpegs")

    conn = get_db()
    asset = conn.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
    if not asset:
        conn.close()
        return jsonify({'error': '素材不存在'}), 404

    source = asset['source'] if 'source' in asset.keys() else ''
    pairs = re.findall(r'第(\d+)期第(\d+)页', source) or re.findall(r'第(\d+)期\s*第(\d+)页', source)
    if not pairs:
        conn.close()
        return jsonify({'error': '无法解析来源期次'}), 400

    pairs = [(int(e), int(p)) for e, p in pairs]
    ep_num, page_num = max(pairs, key=lambda x: x[0])

    try:
        with open(JPEGDIR / "ep_pages.pkl", "rb") as f:
            ep_pages = pickle.load(f)
    except:
        conn.close()
        return jsonify({'error': 'ep_pages.pkl 不存在'}), 500

    ep_files = ep_pages.get(ep_num, [])
    target = next(((tok, fn, jf) for tok, fn, pn, jf in ep_files if pn == page_num), None)
    if not target:
        conn.close()
        return jsonify({'error': f'找不到第{ep_num}期第{page_num}页'}), 404

    file_token, filename, jpeg_folder = target
    ep_dir = JPEGDIR / f"ep{ep_num}"
    ep_dir.mkdir(exist_ok=True)

    # 下载最新版
    r = subprocess.run(
        ["lark-cli", "drive", "+download", "--file-token", file_token, "--output", filename],
        capture_output=True, text=True, cwd=str(ep_dir), env=LARK_ENV, timeout=60
    )
    dest = ep_dir / filename
    if not dest.exists() or dest.stat().st_size < 1000:
        conn.close()
        return jsonify({'error': '下载失败'}), 500

    # 存为新版本
    new_version_id = str(uuid.uuid4())
    ext = dest.suffix.lstrip('.')
    new_filename = f"{asset_id}_sync_{now().replace(' ','_').replace(':','-')}.{ext}"
    import shutil
    shutil.copy2(str(dest), os.path.join(UPLOAD_FOLDER, new_filename))
    size = dest.stat().st_size

    conn.execute("UPDATE versions SET is_current=0 WHERE asset_id=?", (asset_id,))
    conn.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?,?)",
                 (new_version_id, asset_id, new_filename, filename, size, ext, '自动同步新版本', now(), 1))
    conn.execute("UPDATE assets SET updated_at=?, needs_update=0 WHERE id=?", (now(), asset_id))
    conn.commit()

    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail), 200


@app.route('/api/check_updates', methods=['POST'])
def trigger_check_updates():
    """一键检查三类飞书PPT来源，并把新增图片扫描进候选池。"""
    if UPDATE_JOB['running']:
        return jsonify({
            'message': '检测正在进行',
            'status': dict(UPDATE_JOB),
        }), 202

    def run_all_updates():
        result = {'feishu': {}, 'inbox': {}, 'cleanup': {}, 'errors': []}
        UPDATE_JOB.update({
            'running': True,
            'stage': '正在递归扫描飞书共享文件夹',
            'started_at': now(),
            'finished_at': '',
            'result': None,
        })
        try:
            feishu = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, 'sync_feishu_shared.py')],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                timeout=3600,
            )
            output = (feishu.stdout or '').strip()
            result['feishu'] = json.loads(output) if output else {}
            if feishu.returncode:
                result['errors'].append(
                    '飞书共享文件夹扫描失败：'
                    + (feishu.stderr or output or '未知错误')[-300:]
                )
        except Exception as exc:
            result['errors'].append(f'飞书共享文件夹扫描失败：{exc}')

        UPDATE_JOB['stage'] = '正在同步版本管理表'
        try:
            version_sheet = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, 'sync_version_sheet.py')],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                timeout=900,
            )
            if version_sheet.returncode:
                raise RuntimeError(
                    (version_sheet.stderr or version_sheet.stdout or '未知错误')[-300:]
                )
            result['version_sheet'] = json.loads(version_sheet.stdout)
        except Exception as exc:
            result['errors'].append(f'版本管理表同步失败：{exc}')

        UPDATE_JOB['stage'] = '正在扫描新增候选素材'
        try:
            from inventory import scan_library
            result['inbox'] = scan_library()
        except Exception as exc:
            result['errors'].append(f'候选池扫描失败：{exc}')

        UPDATE_JOB['stage'] = '正在计算候选素材价值分层'
        try:
            ranking = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, 'rank_candidates.py')],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if ranking.returncode:
                raise RuntimeError((ranking.stderr or ranking.stdout or '未知错误')[-300:])
            result['ranking'] = json.loads(ranking.stdout)
        except Exception as exc:
            result['errors'].append(f'候选素材分层失败：{exc}')

        UPDATE_JOB['stage'] = '正在识别新增PPT页面文字'
        try:
            ocr = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, 'ocr_search_index.py'), '--limit', '500', '--workers', '4'],
                cwd=BASE_DIR, capture_output=True, text=True, timeout=1800,
            )
            if ocr.returncode:
                raise RuntimeError((ocr.stderr or ocr.stdout or '未知错误')[-300:])
            result['ocr'] = json.loads(ocr.stdout)
        except Exception as exc:
            result['errors'].append(f'PPT文字识别失败：{exc}')

        UPDATE_JOB['stage'] = '正在清理明确无用候选素材'
        try:
            cleanup = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, 'cleanup_pending_noise.py'), '--apply'],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                timeout=600,
            )
            if cleanup.returncode:
                raise RuntimeError((cleanup.stderr or cleanup.stdout or '未知错误')[-300:])
            result['cleanup'] = json.loads(cleanup.stdout)
        except Exception as exc:
            result['errors'].append(f'无用候选素材清理失败：{exc}')
        finally:
            UPDATE_JOB.update({
                'running': False,
                'stage': '检测完成',
                'finished_at': now(),
                'result': result,
            })

    UPDATE_JOB['running'] = True
    UPDATE_JOB['stage'] = '准备检测'
    threading.Thread(target=run_all_updates, daemon=True).start()
    return jsonify({'message': '统一检测已启动'}), 202


@app.route('/api/check_updates/status')
def check_updates_status():
    return jsonify(dict(UPDATE_JOB))


@app.route('/api/inbox/scan', methods=['POST'])
def scan_inbox():
    from inventory import scan_library
    return jsonify(scan_library())


@app.route('/api/academy/sync', methods=['POST'])
def sync_academy():
    return jsonify({'error': '素材库已定位为PPT团队历史配图库，不再同步学院素材'}), 410


@app.route('/api/inbox/stats')
def inbox_stats():
    conn = get_db()
    rows = conn.execute(
        'SELECT status, COUNT(*) count FROM inbox_items GROUP BY status'
    ).fetchall()
    counts = {row['status']: row['count'] for row in rows}
    counts['visual_processed'] = conn.execute(
        'SELECT COUNT(*) FROM inbox_items WHERE phash IS NOT NULL'
    ).fetchone()[0]
    counts['ocr_processed'] = conn.execute(
        "SELECT COUNT(*) FROM inbox_items WHERE TRIM(COALESCE(ocr_text,''))<>''"
    ).fetchone()[0]
    counts['similar_items'] = conn.execute(
        'SELECT COUNT(*) FROM inbox_items WHERE similarity_group IS NOT NULL'
    ).fetchone()[0]
    source_rows = conn.execute(
        "SELECT source_group,COUNT(*) count FROM inbox_items WHERE status<>'missing' GROUP BY source_group"
    ).fetchall()
    counts['sources'] = {row['source_group']: row['count'] for row in source_rows}
    tier_rows = conn.execute(
        "SELECT COALESCE(NULLIF(review_tier,''),'unranked') tier,COUNT(*) count "
        "FROM inbox_items WHERE status='pending' GROUP BY tier"
    ).fetchall()
    counts['tiers'] = {row['tier']: row['count'] for row in tier_rows}
    total = conn.execute('SELECT COUNT(*) FROM inbox_items').fetchone()[0]
    conn.close()
    counts['total'] = total
    return jsonify(counts)


EXCEPTION_LABELS = {
    'missing_page_number': '原始页码未标注',
    'missing_source': '来源期次未识别',
    'invalid_page_number': '页码超出范围',
    'ocr_failed': '文字识别失败',
}


def _exception_types(row):
    """Return only evidence-backed exceptions; never infer from old pending status."""
    found = []
    if row['page_number'] is None:
        found.append('missing_page_number')
    if not (row['episode_label'] or '').strip():
        found.append('missing_source')
    if (row['page_number'] is not None and row['page_count'] is not None
            and (row['page_number'] < 1 or row['page_number'] > row['page_count'])):
        found.append('invalid_page_number')
    if (row['ocr_status'] or '').strip().lower() in {'failed', 'error'}:
        found.append('ocr_failed')
    return found


def _open_exceptions(conn, search=''):
    params = []
    search_clause = ''
    if search:
        search_clause = '''AND (i.filename LIKE ? OR i.relative_path LIKE ?
            OR COALESCE(i.ocr_text,'') LIKE ? OR COALESCE(i.episode_label,'') LIKE ?)'''
        value = f'%{search}%'
        params.extend((value, value, value, value))
    rows = conn.execute(f'''
        SELECT i.* FROM inbox_items i
        WHERE i.source_group IN ('ppt_jpegs','private_jpegs','speech_jpegs')
          AND i.status<>'missing' AND COALESCE(i.search_excluded,0)=0
          {search_clause}
        ORDER BY i.updated_at DESC,i.relative_path
    ''', params).fetchall()
    reviews = {
        (row['item_id'], row['exception_type'])
        for row in conn.execute('''SELECT item_id,exception_type
            FROM inbox_exception_reviews WHERE resolution LIKE 'resolved_%' ''')
    }
    result = []
    for row in rows:
        types = [kind for kind in _exception_types(row) if (row['id'], kind) not in reviews]
        if not types:
            continue
        item = dict(row)
        item['exception_types'] = types
        item['exception_reasons'] = [EXCEPTION_LABELS[kind] for kind in types]
        result.append(item)
    return result


@app.route('/api/exceptions')
def list_exceptions():
    search = request.args.get('q', '').strip()
    kind = request.args.get('type', '').strip()
    limit = min(max(request.args.get('limit', 100, type=int), 1), 200)
    offset = max(request.args.get('offset', 0, type=int), 0)
    conn = get_db()
    items = _open_exceptions(conn, search)
    if kind in EXCEPTION_LABELS:
        items = [item for item in items if kind in item['exception_types']]
    total = len(items)
    conn.close()
    return jsonify({'items': items[offset:offset + limit], 'total': total})


@app.route('/api/exceptions/stats')
def exception_stats():
    conn = get_db()
    items = _open_exceptions(conn)
    counts = {kind: 0 for kind in EXCEPTION_LABELS}
    for item in items:
        for kind in item['exception_types']:
            counts[kind] += 1
    high_similarity_groups = conn.execute('''
        SELECT COUNT(*) FROM (
            SELECT i.similarity_group
            FROM inbox_items i LEFT JOIN similarity_reviews r
              ON r.group_id=i.similarity_group
            WHERE i.source_group IN ('ppt_jpegs','private_jpegs','speech_jpegs')
              AND i.status<>'missing' AND COALESCE(i.search_excluded,0)=0
              AND i.similarity_confidence='high' AND r.group_id IS NULL
            GROUP BY i.similarity_group HAVING COUNT(*)>1
        )
    ''').fetchone()[0]
    conn.close()
    return jsonify({
        'total': len(items), 'types': counts,
        'high_similarity_groups': high_similarity_groups,
        'labels': EXCEPTION_LABELS,
    })


@app.route('/api/exceptions/<item_id>/resolve', methods=['PUT'])
def resolve_exception(item_id):
    data = request.get_json(silent=True) or {}
    action = str(data.get('action', '')).strip()
    note = str(data.get('note', '')).strip()[:500]
    if action not in {'keep', 'correct', 'exclude_non_ppt', 'exclude_cover_summary'}:
        return jsonify({'error': '不支持的处理方式'}), 400
    conn = get_db()
    item = conn.execute('SELECT * FROM inbox_items WHERE id=?', (item_id,)).fetchone()
    if not item:
        conn.close()
        return jsonify({'error': '图片不存在'}), 404
    types = _exception_types(item)
    if not types:
        conn.close()
        return jsonify({'error': '该图片当前没有可确认异常'}), 409
    ts = now()
    if action == 'correct':
        episode_label = str(data.get('episode_label', item['episode_label'] or '')).strip()[:200]
        raw_page = data.get('page_number', item['page_number'])
        try:
            page_number = int(raw_page) if raw_page not in (None, '') else None
        except (TypeError, ValueError):
            conn.close()
            return jsonify({'error': '页码必须是整数'}), 400
        if page_number is not None and page_number < 1:
            conn.close()
            return jsonify({'error': '页码必须大于等于1'}), 400
        if page_number is not None and item['page_count'] and page_number > item['page_count']:
            conn.close()
            return jsonify({'error': f"页码不能超过该PPT的{item['page_count']}页"}), 400
        conn.execute('''UPDATE inbox_items SET episode_label=?,page_number=?,
            search_text=?,updated_at=? WHERE id=?''', (
            episode_label, page_number,
            ' '.join(filter(None, (item['deck_title'], episode_label,
                                   item['relative_path'], item['ocr_text']))),
            ts, item_id))
        resolution = 'resolved_corrected'
    elif action.startswith('exclude_'):
        reason = '确认非PPT页面' if action == 'exclude_non_ppt' else '确认封面/总结页'
        conn.execute('''UPDATE inbox_items SET search_excluded=1,exclusion_reason=?,
            updated_at=? WHERE id=?''', (reason, ts, item_id))
        resolution = 'resolved_excluded'
    else:
        resolution = 'resolved_keep'
    for kind in types:
        conn.execute('''INSERT INTO inbox_exception_reviews
            (item_id,exception_type,resolution,note,reviewed_at) VALUES(?,?,?,?,?)
            ON CONFLICT(item_id,exception_type) DO UPDATE SET
              resolution=excluded.resolution,note=excluded.note,reviewed_at=excluded.reviewed_at''',
                     (item_id, kind, resolution, note, ts))
    conn.execute('INSERT INTO audit_log VALUES (?,?,?,?,?,?)', (
        str(uuid.uuid4()), 'resolve_inbox_exception', 'inbox_item', item_id,
        json.dumps({'action': action, 'types': types, 'note': note}, ensure_ascii=False), ts))
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'action': action, 'resolved_types': types})


@app.route('/api/inbox/process', methods=['POST'])
def process_inbox():
    from processor import process_library
    data = request.get_json(silent=True) or {}
    ocr_limit = min(max(int(data.get('ocr_limit', 0)), 0), 300)
    return jsonify(process_library(ocr_limit=ocr_limit))


@app.route('/api/inbox')
def list_inbox():
    status = request.args.get('status', 'pending').strip()
    tier = request.args.get('tier', '').strip()
    search = request.args.get('q', '').strip()
    similar_only = request.args.get('similar', '') == '1'
    limit = min(max(request.args.get('limit', 60, type=int), 1), 200)
    offset = max(request.args.get('offset', 0, type=int), 0)
    clauses, params = [], []
    if status and status != 'all':
        clauses.append('i.status=?')
        params.append(status)
    if tier and status == 'pending':
        clauses.append('i.review_tier=?')
        params.append(tier)
    if search:
        clauses.append('(i.filename LIKE ? OR i.relative_path LIKE ? OR i.ocr_text LIKE ?)')
        params.extend([f'%{search}%', f'%{search}%', f'%{search}%'])
    if similar_only:
        clauses.append('i.similarity_group IS NOT NULL')
    where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
    conn = get_db()
    total = conn.execute(
        f'SELECT COUNT(*) FROM inbox_items i {where}', params
    ).fetchone()[0]
    rows = conn.execute(f'''
        SELECT i.*, a.name duplicate_asset_name
        FROM inbox_items i
        LEFT JOIN assets a ON a.id=i.duplicate_asset_id
        {where}
        ORDER BY COALESCE(i.quality_score,0) DESC, i.updated_at DESC, i.relative_path
        LIMIT ? OFFSET ?
    ''', [*params, limit, offset]).fetchall()
    conn.close()
    return jsonify({'items': [dict(row) for row in rows], 'total': total})


@app.route('/api/inbox/groups')
def list_inbox_groups():
    search = request.args.get('q', '').strip()
    confidence = request.args.get('confidence', '').strip()
    limit = min(max(request.args.get('limit', 30, type=int), 1), 80)
    offset = max(request.args.get('offset', 0, type=int), 0)
    clauses = ["similarity_group IS NOT NULL", "status IN ('pending','skipped')"]
    params = []
    if search:
        clauses.append('(filename LIKE ? OR relative_path LIKE ? OR ocr_text LIKE ?)')
        params.extend([f'%{search}%', f'%{search}%', f'%{search}%'])
    if confidence in {'high', 'medium', 'low'}:
        clauses.append('similarity_confidence=?')
        params.append(confidence)
    where = ' AND '.join(clauses)
    conn = get_db()
    total = conn.execute(f'''
        SELECT COUNT(*) FROM (
            SELECT similarity_group FROM inbox_items
            WHERE {where}
            GROUP BY similarity_group HAVING COUNT(*) > 1
        )
    ''', params).fetchone()[0]
    group_rows = conn.execute(f'''
        SELECT similarity_group, COUNT(*) item_count, MAX(updated_at) latest,
               MIN(CASE similarity_confidence
                   WHEN 'low' THEN 1 WHEN 'medium' THEN 2 WHEN 'high' THEN 3
                   ELSE 0 END) confidence_rank
        FROM inbox_items
        WHERE {where}
        GROUP BY similarity_group
        HAVING COUNT(*) > 1
        ORDER BY latest DESC, item_count DESC
        LIMIT ? OFFSET ?
    ''', [*params, limit, offset]).fetchall()
    groups = []
    for group_row in group_rows:
        review = conn.execute(
            'SELECT relation,note,reviewed_at FROM similarity_reviews WHERE group_id=?',
            (group_row['similarity_group'],)
        ).fetchone()
        members = conn.execute('''
            SELECT id,relative_path,source_group,filename,size,status,ocr_text,
                   similarity_group,similarity_distance,similarity_confidence
            FROM inbox_items
            WHERE similarity_group=? AND status IN ('pending','skipped')
            ORDER BY status,relative_path
        ''', (group_row['similarity_group'],)).fetchall()
        groups.append({
            'id': group_row['similarity_group'],
            'item_count': group_row['item_count'],
            'confidence': {1: 'low', 2: 'medium', 3: 'high'}.get(
                group_row['confidence_rank'], 'low'
            ),
            'review': dict(review) if review else None,
            'items': [dict(member) for member in members],
        })
    conn.close()
    return jsonify({'groups': groups, 'total': total})


@app.route('/api/inbox/groups/<group_id>/review', methods=['PUT'])
def review_inbox_group(group_id):
    data = request.get_json(silent=True) or {}
    relation = str(data.get('relation', '')).strip()
    note = str(data.get('note', '')).strip()[:500]
    labels = {
        'versions': '同一素材的不同版本',
        'template': '仅模板相同',
        'false_match': '误匹配',
        'uncertain': '待进一步确认',
    }
    if relation not in labels:
        return jsonify({'error': '不支持的组关系'}), 400
    conn = get_db()
    exists = conn.execute(
        'SELECT 1 FROM inbox_items WHERE similarity_group=?', (group_id,)
    ).fetchone()
    if not exists:
        conn.close()
        return jsonify({'error': '相似组不存在'}), 404
    ts = now()
    conn.execute('''
        INSERT INTO similarity_reviews(group_id,relation,note,reviewed_at)
        VALUES(?,?,?,?)
        ON CONFLICT(group_id) DO UPDATE SET
            relation=excluded.relation,note=excluded.note,reviewed_at=excluded.reviewed_at
    ''', (group_id, relation, note, ts))
    conn.execute(
        'INSERT INTO audit_log VALUES (?,?,?,?,?,?)',
        (str(uuid.uuid4()), 'review_similarity_group', 'similarity_group',
         group_id, labels[relation] + (f'；{note}' if note else ''), ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'relation': relation, 'label': labels[relation]})


@app.route('/api/inbox/groups/<group_id>/batch-status', methods=['PUT'])
def batch_update_inbox_group(group_id):
    data = request.get_json(silent=True) or {}
    status = str(data.get('status', '')).strip()
    item_ids = [str(value) for value in data.get('item_ids', []) if value]
    if status not in {'pending', 'skipped'}:
        return jsonify({'error': '不支持的状态'}), 400
    if not item_ids or len(item_ids) > 100:
        return jsonify({'error': '请选择 1–100 张图片'}), 400
    conn = get_db()
    placeholders = ','.join('?' * len(item_ids))
    valid_rows = conn.execute(f'''
        SELECT id FROM inbox_items
        WHERE similarity_group=? AND id IN ({placeholders})
          AND status IN ('pending','skipped')
    ''', [group_id, *item_ids]).fetchall()
    valid_ids = [row['id'] for row in valid_rows]
    if len(valid_ids) != len(set(item_ids)):
        conn.close()
        return jsonify({'error': '所选图片不属于该相似组或不可修改'}), 400
    ts = now()
    conn.executemany(
        'UPDATE inbox_items SET status=?,updated_at=? WHERE id=?',
        [(status, ts, item_id) for item_id in valid_ids]
    )
    conn.execute(
        'INSERT INTO audit_log VALUES (?,?,?,?,?,?)',
        (str(uuid.uuid4()), 'batch_inbox_status', 'similarity_group', group_id,
         f'{status}: {len(valid_ids)} items', ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'updated': len(valid_ids), 'status': status})


@app.route('/api/inbox/<item_id>', methods=['PUT'])
def update_inbox_item(item_id):
    data = request.get_json(silent=True) or {}
    status = data.get('status', '').strip()
    if status not in {'pending', 'skipped'}:
        return jsonify({'error': '不支持的状态'}), 400
    conn = get_db()
    result = conn.execute(
        'UPDATE inbox_items SET status=?, updated_at=? WHERE id=?',
        (status, now(), item_id)
    )
    conn.commit()
    conn.close()
    if not result.rowcount:
        return jsonify({'error': '待处理素材不存在'}), 404
    return jsonify({'ok': True})


@app.route('/api/inbox/deck-status', methods=['PUT'])
def update_inbox_deck_status():
    data = request.get_json(silent=True) or {}
    deck_key = str(data.get('deck_key', '')).strip()
    status = str(data.get('status', '')).strip()
    if not deck_key or status not in {'pending', 'skipped'}:
        return jsonify({'error': '参数无效'}), 400
    conn = get_db()
    rows = conn.execute(
        "SELECT id FROM inbox_items WHERE deck_key=? AND status IN ('pending','skipped')",
        (deck_key,)
    ).fetchall()
    if not rows:
        conn.close()
        return jsonify({'error': '没有可处理的同PPT素材'}), 404
    ts = now()
    conn.execute(
        "UPDATE inbox_items SET status=?,updated_at=? "
        "WHERE deck_key=? AND status IN ('pending','skipped')",
        (status, ts, deck_key)
    )
    conn.execute(
        'INSERT INTO audit_log (id,action,target_type,target_id,detail,created_at) '
        'VALUES (?,?,?,?,?,?)',
        (str(uuid.uuid4()), 'batch_deck_status', 'inbox_deck', deck_key,
         json.dumps({'status': status, 'count': len(rows)}, ensure_ascii=False), ts)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'updated': len(rows), 'status': status})


@app.route('/api/inbox/<item_id>/suggestions')
def inbox_suggestions(item_id):
    from suggestions import suggest
    conn = get_db()
    item = conn.execute(
        'SELECT relative_path,filename,ocr_text FROM inbox_items WHERE id=?', (item_id,)
    ).fetchone()
    conn.close()
    if not item:
        return jsonify({'error': '待处理素材不存在'}), 404
    return jsonify(suggest(item['relative_path'], item['filename'], item['ocr_text'] or ''))


@app.route('/api/inbox/<item_id>/target-suggestions')
def inbox_target_suggestions(item_id):
    from suggestions import suggest
    conn = get_db()
    item = conn.execute(
        'SELECT relative_path,filename,ocr_text FROM inbox_items WHERE id=?', (item_id,)
    ).fetchone()
    if not item:
        conn.close()
        return jsonify({'error': '待处理素材不存在'}), 404
    hint = suggest(item['relative_path'], item['filename'], item['ocr_text'] or '')
    assets = conn.execute('''
        SELECT a.id,a.name,a.source,a.description,COUNT(DISTINCT v.id) version_count,
               GROUP_CONCAT(t.name, ' ') tags
        FROM assets a
        LEFT JOIN versions v ON v.asset_id=a.id
        LEFT JOIN asset_tags at ON at.asset_id=a.id
        LEFT JOIN tags t ON t.id=at.tag_id
        WHERE a.deleted_at IS NULL
        GROUP BY a.id
    ''').fetchall()
    conn.close()
    terms = [hint['name'], *hint['tags']]
    terms = [term.lower() for term in terms if len(term.strip()) >= 2]
    ranked = []
    for asset in assets:
        name = (asset['name'] or '').lower()
        haystack = ' '.join([
            name, (asset['source'] or '').lower(),
            (asset['description'] or '').lower(), (asset['tags'] or '').lower()
        ])
        score = sum((4 if term in name else 1) for term in terms if term in haystack)
        if score:
            result = dict(asset)
            result['score'] = score
            ranked.append(result)
    ranked.sort(key=lambda value: (-value['score'], -value['version_count'], value['name']))
    return jsonify({'suggestions': ranked[:8], 'basis': hint})


@app.route('/api/inbox/<item_id>/import', methods=['POST'])
def import_inbox_item(item_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    item = conn.execute('SELECT * FROM inbox_items WHERE id=?', (item_id,)).fetchone()
    if not item:
        conn.close()
        return jsonify({'error': '待处理素材不存在'}), 404
    if item['status'] == 'imported':
        conn.close()
        return jsonify({'error': '该素材已经入库'}), 409

    source_path = (Path(BASE_DIR) / item['relative_path']).resolve()
    base_path = Path(BASE_DIR).resolve()
    if base_path not in source_path.parents or not source_path.is_file():
        conn.close()
        return jsonify({'error': '原始图片不存在'}), 404

    asset_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    ext = source_path.suffix.lower().lstrip('.')
    stored_filename = f'{asset_id}_v1.{ext}'
    shutil.copy2(source_path, Path(UPLOAD_FOLDER) / stored_filename)
    ts = now()
    name = (data.get('name') or source_path.stem).strip()
    description = (data.get('description') or '').strip()
    source = (data.get('source') or item['relative_path']).strip()
    conn.execute(
        'INSERT INTO assets (id,name,description,source,created_at,updated_at) VALUES (?,?,?,?,?,?)',
        (asset_id, name, description, source, ts, ts)
    )
    conn.execute('''
        INSERT INTO versions
        (id,asset_id,filename,original_name,size,ext,version_note,created_at,is_current)
        VALUES (?,?,?,?,?,?,?,?,1)
    ''', (version_id, asset_id, stored_filename, source_path.name, item['size'], ext,
          '从待处理素材工作台入库', ts))
    for tag_name in data.get('tags', []):
        tag_name = str(tag_name).strip()
        if not tag_name:
            continue
        tag = conn.execute('SELECT id FROM tags WHERE name=?', (tag_name,)).fetchone()
        tag_id = tag['id'] if tag else str(uuid.uuid4())
        if not tag:
            conn.execute('INSERT INTO tags (id,name) VALUES (?,?)', (tag_id, tag_name))
        conn.execute('INSERT OR IGNORE INTO asset_tags VALUES (?,?)', (asset_id, tag_id))
    conn.execute(
        "UPDATE inbox_items SET status='imported', imported_asset_id=?, updated_at=? WHERE id=?",
        (asset_id, ts, item_id)
    )
    conn.commit()
    detail = get_asset_detail(conn, asset_id)
    conn.close()
    return jsonify(detail), 201


@app.route('/api/inbox/<item_id>/add-version', methods=['POST'])
def import_inbox_as_version(item_id):
    data = request.get_json(silent=True) or {}
    target_asset_id = str(data.get('target_asset_id', '')).strip()
    version_note = str(data.get('version_note', '')).strip() or '从待处理素材工作台添加'
    make_current = bool(data.get('make_current', True))
    conn = get_db()
    item = conn.execute('SELECT * FROM inbox_items WHERE id=?', (item_id,)).fetchone()
    target = conn.execute(
        'SELECT id,name FROM assets WHERE id=? AND deleted_at IS NULL', (target_asset_id,)
    ).fetchone()
    if not item:
        conn.close()
        return jsonify({'error': '待处理素材不存在'}), 404
    if item['status'] == 'imported':
        conn.close()
        return jsonify({'error': '该素材已经处理过'}), 409
    if not target:
        conn.close()
        return jsonify({'error': '目标素材不存在'}), 404
    source_path = (Path(BASE_DIR) / item['relative_path']).resolve()
    base_path = Path(BASE_DIR).resolve()
    if base_path not in source_path.parents or not source_path.is_file():
        conn.close()
        return jsonify({'error': '原始图片不存在'}), 404

    version_number = conn.execute(
        'SELECT COUNT(*) FROM versions WHERE asset_id=?', (target_asset_id,)
    ).fetchone()[0] + 1
    ext = source_path.suffix.lower().lstrip('.')
    stored_filename = f'{target_asset_id}_v{version_number}_{uuid.uuid4().hex[:8]}.{ext}'
    shutil.copy2(source_path, Path(UPLOAD_FOLDER) / stored_filename)
    ts = now()
    if make_current:
        conn.execute('UPDATE versions SET is_current=0 WHERE asset_id=?', (target_asset_id,))
    conn.execute('''
        INSERT INTO versions
        (id,asset_id,filename,original_name,size,ext,version_note,created_at,is_current)
        VALUES (?,?,?,?,?,?,?,?,?)
    ''', (
        str(uuid.uuid4()), target_asset_id, stored_filename, source_path.name,
        item['size'], ext, version_note, ts, 1 if make_current else 0
    ))
    conn.execute('UPDATE assets SET updated_at=? WHERE id=?', (ts, target_asset_id))
    conn.execute(
        "UPDATE inbox_items SET status='imported',imported_asset_id=?,updated_at=? WHERE id=?",
        (target_asset_id, ts, item_id)
    )
    conn.execute(
        'INSERT INTO audit_log VALUES (?,?,?,?,?,?)',
        (
            str(uuid.uuid4()), 'add_version_from_inbox', 'asset', target_asset_id,
            f"{target['name']} ← {item['relative_path']}", ts
        )
    )
    conn.commit()
    detail = get_asset_detail(conn, target_asset_id)
    conn.close()
    return jsonify(detail), 201


@app.route('/inbox-files/<item_id>')
def inbox_file(item_id):
    conn = get_db()
    item = conn.execute('SELECT relative_path FROM inbox_items WHERE id=?', (item_id,)).fetchone()
    conn.close()
    if not item:
        abort(404)
    source_path = (Path(BASE_DIR) / item['relative_path']).resolve()
    base_path = Path(BASE_DIR).resolve()
    if base_path not in source_path.parents or not source_path.is_file():
        abort(404)
    return send_from_directory(source_path.parent, source_path.name)


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


if __name__ == '__main__':
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    backup_path = daily_backup()
    init_db()
    if backup_path:
        print(f'今日数据库备份：{backup_path}')
    print('图片素材库已启动：http://127.0.0.1:5001')
    app.run(debug=False, port=5001)
