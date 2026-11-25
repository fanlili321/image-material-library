#!/usr/bin/env python3
"""Build and query structured metadata for retained historical PPT pages."""

import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
PPT_SOURCES = ('ppt_jpegs', 'private_jpegs', 'speech_jpegs')

SYNONYM_GROUPS = (
    ('指数增强', '指增'),
    ('沪深300', 'hs300', '沪深三百'),
    ('中证500', 'zz500', '中证五百'),
    ('中证1000', 'zz1000', '中证一千'),
    ('红利', '高股息'),
    ('估值', '估直'),
    ('市盈率', 'pe', '估值倍数'),
    ('市净率', 'pb'),
    ('定期投资', '定投'),
    ('资产配置', '配置组合'),
    ('私募基金', '私募'),
    ('超额收益率', '超额收益'),
)


def clean_text(value):
    value = (value or '').replace('\u200e', '').replace('\u200f', '').replace('\ufeff', '')
    value = value.lower()
    value = re.sub(r'[\s·•・_\-/－—–（）()\[\]【】:：,，.。、？?！!]+', '', value)
    for canonical, *aliases in SYNONYM_GROUPS:
        for alias in sorted(aliases, key=len, reverse=True):
            value = value.replace(alias.lower(), canonical.lower())
    return value


def ensure_columns(conn):
    existing = {row[1] for row in conn.execute('PRAGMA table_info(inbox_items)')}
    columns = {
        'deck_title': "TEXT DEFAULT ''",
        'episode_label': "TEXT DEFAULT ''",
        'page_number': 'INTEGER DEFAULT NULL',
        'page_count': 'INTEGER DEFAULT NULL',
        'search_text': "TEXT DEFAULT ''",
        'search_excluded': 'INTEGER DEFAULT 0',
        'exclusion_reason': "TEXT DEFAULT ''",
        'ocr_status': "TEXT DEFAULT ''",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f'ALTER TABLE inbox_items ADD COLUMN {name} {definition}')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_inbox_ppt_page ON inbox_items(source_group,search_excluded,page_number)')


def parse_page(relative_path, source_group, filename):
    path = Path(relative_path)
    clean_name = filename.replace('\u200e', '').replace('\u200f', '').replace('\ufeff', '')
    stem = Path(clean_name).stem
    match = re.search(r'(?:page[_ .-]*|[.．])([0-9]{1,4})(?:的副本)?$', stem, re.I)
    if not match and source_group in ('ppt_jpegs', 'private_jpegs'):
        match = re.search(r'(?<!\d)([0-9]{1,3})$', stem)
    page = int(match.group(1)) if match else None
    title = stem[:match.start()].strip(' .．_-') if match else stem
    parts = path.parts
    episode = ''
    if source_group in ('ppt_jpegs', 'private_jpegs'):
        ep = next((re.fullmatch(r'ep(\d+)', part, re.I) for part in parts if re.fullmatch(r'ep(\d+)', part, re.I)), None)
        if ep:
            kind = '公募直播' if source_group == 'ppt_jpegs' else '私募直播'
            episode = f'{kind}第{int(ep.group(1))}期'
        elif 'unclassified' in parts:
            index = parts.index('unclassified')
            folder = parts[index + 1] if len(parts) > index + 1 else path.parent.name
            episode = f'公募专题：{folder}'
    elif source_group == 'speech_jpegs':
        date_match = next((re.fullmatch(r'(20\d{2})(\d{2})(\d{2})[a-z]?', part, re.I) for part in parts if re.fullmatch(r'(20\d{2})(\d{2})(\d{2})[a-z]?', part, re.I)), None)
        if date_match:
            episode = f'对外演讲 {date_match.group(1)}-{date_match.group(2)}-{date_match.group(3)}'
        if not title or re.fullmatch(r'page', title, re.I):
            title = episode or path.parent.name
    title = title or path.parent.name
    parent = path.parent.as_posix()
    deck_key = f'{source_group}|{parent}|{title}'
    return title, episode, page, deck_key


def rebuild_index(conn=None):
    owns = conn is None
    conn = conn or sqlite3.connect(DB_PATH)
    ensure_columns(conn)
    placeholders = ','.join('?' for _ in PPT_SOURCES)
    rows = conn.execute(f'''SELECT id,relative_path,source_group,filename,COALESCE(ocr_text,'')
                            FROM inbox_items WHERE source_group IN ({placeholders})
                              AND status<>'missing' ''', PPT_SOURCES).fetchall()
    parsed = []
    counts = {}
    max_pages = {}
    for item_id, relative_path, source_group, filename, ocr_text in rows:
        title, episode, page, deck_key = parse_page(relative_path, source_group, filename)
        parsed.append((item_id, relative_path, title, episode, page, deck_key, ocr_text))
        if page is not None:
            counts[deck_key] = counts.get(deck_key, 0) + 1
            max_pages[deck_key] = max(max_pages.get(deck_key, 0), page)
    updated = excluded = 0
    summary_words = ('总结', '谢谢', '感谢观看', '感谢聆听', 'thankyou', 'q&a', '答疑')
    for item_id, relative_path, title, episode, page, deck_key, ocr_text in parsed:
        page_count = max_pages.get(deck_key)
        normalized_ocr = clean_text(ocr_text)
        reason = ''
        if page == 1:
            reason = '封面页'
        elif any(clean_text(word) in normalized_ocr for word in summary_words):
            reason = '总结页'
        elif page is not None and page_count and counts.get(deck_key, 0) >= 3 and page == page_count:
            reason = '末页/总结页'
        search_text = ' '.join(filter(None, (title, episode, relative_path, ocr_text)))
        conn.execute('''UPDATE inbox_items SET deck_key=?,deck_title=?,episode_label=?,page_number=?,
                        page_count=?,search_text=?,search_excluded=?,exclusion_reason=? WHERE id=?''',
                     (deck_key, title, episode, page, page_count, search_text, int(bool(reason)), reason, item_id))
        updated += 1
        excluded += bool(reason)
    conn.commit()
    if owns:
        conn.close()
    return {'indexed': updated, 'excluded': excluded, 'searchable': updated - excluded}


def _bigrams(value):
    return {value[i:i + 2] for i in range(max(0, len(value) - 1))}


def fuzzy_similarity(term, text):
    if not term or not text:
        return 0.0
    if term in text:
        return 1.0
    if len(term) < 3:
        return 0.0
    grams = _bigrams(term)
    text_grams = _bigrams(text)
    overlap = len(grams & text_grams) / max(1, len(grams))
    match = SequenceMatcher(None, term, text, autojunk=False).find_longest_match()
    character_coverage = match.size / max(1, len(term))
    return max(character_coverage * .88, overlap * .9)


def score_row(row, query):
    terms = [clean_text(part) for part in re.split(r'\s+', query.strip()) if clean_text(part)]
    if not terms:
        return None
    fields = (
        ('ocr', clean_text(row['ocr_text']), 110),
        ('title', clean_text(row['deck_title']), 85),
        ('episode', clean_text(row['episode_label']), 70),
        ('path', clean_text(row['relative_path']), 35),
    )
    total = 0.0
    matched = []
    for term in terms:
        candidates = []
        for field_name, text, weight in fields:
            similarity = fuzzy_similarity(term, text)
            if similarity >= .66:
                exact_bonus = 30 if term in text else 0
                candidates.append((weight * similarity + exact_bonus, field_name, similarity))
        if not candidates:
            return None
        best = max(candidates)
        total += best[0]
        matched.append(best[1])
    if len(set(matched)) == 1:
        total += 8
    return round(total, 2)


if __name__ == '__main__':
    print(rebuild_index())
