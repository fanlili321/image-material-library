#!/usr/bin/env python3
"""Assign explainable review tiers to pending material candidates."""

import json
import re
import sqlite3
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'
NOISE = re.compile(r'封面|目录|免责|二维码|谢谢|感谢观看|直播预告|直播回放|屏幕录制|录屏|手机截图', re.I)
VALUE = re.compile(r'收益|回撤|估值|规模|指数|基金|股票|债券|资产配置|分红|超额|风险|星级|组合')


def episode(path):
    match = re.search(r'/ep(\d+)', path)
    return int(match.group(1)) if match else 0


def speech_date(path):
    match = re.search(r'/(20\d{6})', path)
    return int(match.group(1)) if match else 0


def is_cover(path):
    return bool(re.search(r'\.0*1\.(?:jpe?g|png|webp)$', path, re.I))


def get_deck_key(path, filename, source):
    parent = str(Path(path).parent)
    if source in {'ppt_jpegs', 'private_jpegs'}:
        title = re.sub(r'\.\d{3}\.(?:jpe?g|png|webp)$', '', filename, flags=re.I)
        return f'{parent}/{title}'
    return parent


def rank(row):
    item_id, path, filename, source, confidence = row
    text = f'{path} {filename}'
    score = 0
    reasons = []
    if source == 'version_sheet_jpegs':
        score += 100; reasons.append('版本管理表')
    elif source in {'ppt_jpegs', 'private_jpegs'} and episode(path) >= 458:
        score += 75; reasons.append('458期及以后')
    elif source == 'speech_jpegs' and speech_date(path) >= 20260701:
        score += 75; reasons.append('2026年7月起对外演讲')
    else:
        score += 15 if source in {'ppt_jpegs', 'private_jpegs'} else 20
    if VALUE.search(text):
        score += 25; reasons.append('金融数据主题')
    if confidence in {'high', 'medium'}:
        score += 10; reasons.append('存在视觉相似图')
    if is_cover(path):
        score -= 70; reasons.append('首页或封面')
    if NOISE.search(text):
        score -= 100; reasons.append('明确低价值类型')
    tier = 'priority' if score >= 60 else ('recommended' if score >= 35 else 'archive')
    return {
        'score': score,
        'tier': tier,
        'reason': '；'.join(reasons) or '普通历史PPT页',
        'deck_key': get_deck_key(path, filename, source),
        'id': item_id,
        'path': path,
    }


def main():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id,relative_path,filename,source_group,similarity_confidence "
        "FROM inbox_items WHERE status='pending'"
    ).fetchall()
    ranked = [rank(row) for row in rows]
    priority_by_deck = {}
    for item in ranked:
        if item['tier'] == 'priority':
            priority_by_deck.setdefault(item['deck_key'], []).append(item)
    demoted = 0
    for members in priority_by_deck.values():
        members.sort(key=lambda item: (-item['score'], item['path']))
        for item in members[3:]:
            item['tier'] = 'recommended'
            item['reason'] += '；同一PPT优先队列最多保留3页'
            demoted += 1
    conn.executemany(
        'UPDATE inbox_items SET quality_score=?,review_tier=?,tier_reason=?,deck_key=? WHERE id=?',
        [(item['score'], item['tier'], item['reason'], item['deck_key'], item['id'])
         for item in ranked]
    )
    conn.commit()
    counts = dict(conn.execute(
        "SELECT review_tier,COUNT(*) FROM inbox_items WHERE status='pending' GROUP BY review_tier"
    ).fetchall())
    conn.close()
    print(json.dumps({'ranked': len(ranked), 'demoted_same_deck': demoted, 'tiers': counts}, ensure_ascii=False))


if __name__ == '__main__':
    main()
