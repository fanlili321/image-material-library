#!/usr/bin/env python3
"""Read-only precision audit for historical PPT metadata and taxonomy."""

import json
import sqlite3

from page_taxonomy import DB_PATH, contains

PPT_SOURCES = ('ppt_jpegs', 'private_jpegs', 'speech_jpegs')


def audit():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    placeholders = ','.join('?' for _ in PPT_SOURCES)
    active = f"""source_group IN ({placeholders}) AND status<>'missing'
        AND COALESCE(search_excluded,0)=0"""

    totals = conn.execute(
        f'''SELECT COUNT(*) pages,
                   SUM(page_number IS NULL) missing_page,
                   SUM(TRIM(COALESCE(episode_label,''))='') missing_source,
                   SUM(page_number IS NOT NULL AND page_count IS NOT NULL
                       AND (page_number<1 OR page_number>page_count)) invalid_page
            FROM inbox_items WHERE {active}''', PPT_SOURCES
    ).fetchone()

    rows = conn.execute('''
        SELECT t.item_id,t.tag_path,t.matched_keyword,i.ocr_text
        FROM inbox_page_tags t JOIN inbox_items i ON i.id=t.item_id
        WHERE t.confidence>=0.8 AND t.matched_keyword<>''
    ''').fetchall()
    unsupported = [dict(row) for row in rows if not all(
        contains(row['ocr_text'], term) for term in row['matched_keyword'].split('+')
    )]

    conn.close()
    return {
        'pages': totals['pages'],
        'missing_page_number': totals['missing_page'],
        'missing_source_label': totals['missing_source'],
        'invalid_page_number': totals['invalid_page'],
        'narrow_tags_without_page_evidence': len(unsupported),
        'passed': not (totals['missing_source'] or totals['invalid_page'] or unsupported),
        'note': '缺少页码会单独标注，不会伪造页码；它不计入 passed。',
    }


if __name__ == '__main__':
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
