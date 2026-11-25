#!/usr/bin/env python3
"""Rule-based, auditable tree taxonomy for historical PPT pages."""

import json
import re
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'

RULES = {
    '内容主题/市场与宏观/A股': ('a股', '万得全a'),
    '内容主题/市场与宏观/港股': ('港股', '恒生'),
    '内容主题/市场与宏观/美股': ('美股', '标普', '纳斯达克', '道琼斯'),
    '内容主题/市场与宏观/牛熊周期': ('牛市', '熊市', '市场底部', '牛熊'),
    '内容主题/市场与宏观/利率与汇率': ('利率', '降息', '加息', '汇率', '美元'),
    '内容主题/指数基金/宽基指数': (
        '沪深300', '中证500', '中证1000', '中证a500', '中证a50',
        '上证180', '北证50', '中证全指', '科创50', '创业板',
    ),
    '内容主题/指数基金/指数基金基础': ('指数基金',),
    '内容主题/指数基金/红利指数': ('红利', '高股息'),
    '内容主题/指数基金/行业指数': (
        '行业指数', ('医药', '指数'), ('消费', '指数'), ('科技', '指数'),
        ('金融地产', '指数'), ('新能源', '指数'),
    ),
    '内容主题/指数基金/策略指数': ('策略指数', '价值指数', '成长指数', '质量指数', '自由现金流'),
    '内容主题/指数基金/指数增强': ('指数增强', '指增', '超额收益'),
    '内容主题/主动基金/基金经理': ('基金经理',),
    '内容主题/主动基金/主动基金策略': ('主动基金',),
    '内容主题/资产配置/股债配置': ('股债', '资产配置', '风险偏好'),
    '内容主题/资产配置/多资产概览': ('大类资产估值表', '四大类资产', '多资产配置'),
    '内容主题/资产配置/定投': ('定投', '微笑曲线'),
    '内容主题/资产配置/养老规划': ('养老', '退休'),
    '内容主题/资产配置/再平衡': ('再平衡', '调仓'),
    '内容主题/投资方法/估值与星级': ('螺丝钉星级', '估值指标', '估值方法', '几星级', '估值'),
    '内容主题/投资方法/止盈与卖出': ('如何止盈', '分批止盈', '止盈策略', '卖出逻辑', '止盈'),
    '内容主题/投资方法/网格与套利': ('网格交易', '套利'),
    '内容主题/投资方法/价值投资': ('价值投资', '巴菲特'),
    '内容主题/基金实务/基金报告': ('基金年报', '基金季报', '年报怎么看', '季报怎么看', '年报', '季报'),
    '内容主题/基金实务/ETF与场内基金': ('场内基金', '指数增强ETF', 'ETF基金', 'ETF溢价'),
    '内容主题/家庭财富/个税与税优': ('个税汇算', '税收优惠', '税优', '个税', '汇算'),
    '内容主题/家庭财富/信托': ('信托产品', '家庭信托', '家族信托', '信托'),
    '内容主题/家庭财富/保险': ('保险产品', '保险基金', '保险主题', '保险'),
    '内容主题/现金管理/货币基金': ('现金管理', '货币基金'),
    '内容主题/其他资产/REITs': ('reits', 'reits基金', '房地产信托基金'),
    '内容主题/固收/债券基金': ('债券基金', '债基', '固收', '短债', '长债', '纯债'),
    '内容主题/固收/国债': ('特别国债', '国债基金', '国债收益率'),
    '内容主题/固收/可转债': ('可转债',),
    '内容主题/黄金与商品/黄金': ('黄金',),
    '内容主题/私募/私募基金': ('私募', '量化', 'cta'),
    '内容主题/投顾组合/月薪宝': ('月薪宝',),
    '内容主题/投顾组合/365组合': ('365', '三六五'),
    '内容主题/投顾组合/90天组合': ('90天投顾组合', '90天组合'),
    '内容主题/投顾组合/主动优选': ('主动优选',),
    '内容主题/投顾组合/指数增强': ('指数增强投顾组合', '金钉宝指数增强', '指数增强组合'),
    '内容主题/投顾组合/全球股票指数': (
        '全球指数投顾组合', '全球股票指数的投顾组合',
        '全球股票指数组合', '全球股票投顾',
    ),
    '内容主题/投顾组合/组合总览': ('投顾组合一览',),
}


def normalize(value):
    return re.sub(r'\s+', '', (value or '').lower())


def contains(text, keyword):
    """Literal Chinese match; PE/PB must be standalone ASCII tokens."""
    raw = (text or '').lower()
    key = (keyword or '').lower()
    if key in {'pe', 'pb'}:
        return bool(re.search(rf'(?<![a-z]){key}(?![a-z])', raw))
    return normalize(key) in normalize(raw)


def pattern_matches(text, pattern):
    terms = pattern if isinstance(pattern, tuple) else (pattern,)
    return all(contains(text, term) for term in terms)


def pattern_label(pattern):
    return '+'.join(pattern) if isinstance(pattern, tuple) else pattern


def occurrence_count(text, keyword):
    raw = (text or '').lower()
    key = (keyword or '').lower()
    if key in {'pe', 'pb'}:
        return len(re.findall(rf'(?<![a-z]){key}(?![a-z])', raw))
    return normalize(raw).count(normalize(key))


def is_primary_theme(path, text, pattern, title=''):
    """Extra precision for broad topics that are often mentioned in passing."""
    terms = pattern if isinstance(pattern, tuple) else (pattern,)
    if path == '内容主题/市场与宏观/A股':
        return occurrence_count(text, terms[0]) >= 2
    if path == '内容主题/指数基金/行业指数':
        # The subject term (医药/消费/科技/行业指数...) must recur on the page.
        return (occurrence_count(text, terms[0]) >= 2 or
                (contains(title, terms[0]) and contains(title, '指数')))
    if path == '内容主题/指数基金/指数基金基础':
        return occurrence_count(text, '指数基金') >= 2
    if path == '内容主题/主动基金/主动基金策略':
        active_count = occurrence_count(text, '主动基金')
        index_count = occurrence_count(text, '指数基金')
        opening = normalize(text)[:80]
        index_led = ('指数基金是' in opening or '指数基金的好处' in opening
                     or '指数基金投资' in opening)
        return active_count >= 2 and active_count > index_count and not index_led
    broad_primary = {
        '内容主题/投资方法/估值与星级': ('估值',),
        '内容主题/投资方法/止盈与卖出': ('止盈',),
        '内容主题/基金实务/基金报告': ('年报', '季报'),
        '内容主题/家庭财富/个税与税优': ('个税', '汇算'),
        '内容主题/家庭财富/信托': ('信托',),
        '内容主题/家庭财富/保险': ('保险',),
    }
    if path in broad_primary and len(terms) == 1 and terms[0] in broad_primary[path]:
        return occurrence_count(text, terms[0]) >= 2 or contains(title, terms[0])
    return True


TITLE_SAFE_PATHS = {
    '内容主题/投资方法/止盈与卖出', '内容主题/投资方法/网格与套利',
    '内容主题/投资方法/价值投资', '内容主题/基金实务/基金报告',
    '内容主题/家庭财富/个税与税优', '内容主题/家庭财富/信托',
    '内容主题/家庭财富/保险', '内容主题/其他资产/REITs',
}


def ensure_schema(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS page_taxonomy (
            path TEXT PRIMARY KEY, label TEXT NOT NULL, parent_path TEXT DEFAULT '', depth INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inbox_page_tags (
            item_id TEXT NOT NULL, tag_path TEXT NOT NULL, confidence REAL NOT NULL,
            matched_keyword TEXT DEFAULT '', PRIMARY KEY(item_id,tag_path)
        );
        CREATE INDEX IF NOT EXISTS idx_page_tags_path ON inbox_page_tags(tag_path);
    ''')
    paths = set(RULES)
    paths.update((
        '内容主题/待细分/公募页面', '内容主题/待细分/私募页面',
        '内容主题/待细分/对外演讲页面', '内容主题/待细分/文字信息不足',
    ))
    valid_paths = set()
    for path in sorted(paths):
        parts = path.split('/')
        for depth in range(1, len(parts) + 1):
            current = '/'.join(parts[:depth])
            valid_paths.add(current)
            parent = '/'.join(parts[:depth - 1])
            conn.execute('INSERT OR IGNORE INTO page_taxonomy(path,label,parent_path,depth) VALUES(?,?,?,?)',
                         (current, parts[depth - 1], parent, depth))
    placeholders = ','.join('?' for _ in valid_paths)
    conn.execute(f'DELETE FROM page_taxonomy WHERE path NOT IN ({placeholders})', tuple(valid_paths))


def classify_all():
    conn = sqlite3.connect(DB_PATH)
    ensure_schema(conn)
    rows = conn.execute("""SELECT id,COALESCE(deck_title,''),COALESCE(ocr_text,''),source_group
        FROM inbox_items WHERE source_group IN ('ppt_jpegs','private_jpegs','speech_jpegs')
          AND status<>'missing' AND COALESCE(search_excluded,0)=0""").fetchall()
    conn.execute('DELETE FROM inbox_page_tags')
    tagged = theme_fallback = 0
    for item_id, title, ocr, source_group in rows:
        title_text, ocr_text = title or '', ocr or ''
        candidates = []
        for path, patterns in RULES.items():
            for pattern in patterns:
                keyword = pattern_label(pattern)
                in_title = pattern_matches(title_text, pattern)
                in_ocr = pattern_matches(ocr_text, pattern) and is_primary_theme(
                    path, ocr_text, pattern, title_text)
                if path == '内容主题/主动基金/基金经理':
                    manager_markers = ('任职', '从业', '管理规模', '代表基金', '擅长', '年化回报', '基金经理精讲')
                    in_ocr = in_ocr and any(contains(ocr_text, marker) for marker in manager_markers)
                    # 指数基金页面经常用“少部分优秀基金经理”作对照，不能因此
                    # 归入主动基金。只有基金经理是页面主角时才保留。
                    if contains(title_text, '指数基金'):
                        in_ocr = in_ocr and occurrence_count(ocr_text, '基金经理') >= 3
                if path == '内容主题/主动基金/主动基金策略' and contains(title_text, '指数基金'):
                    normalized_title = normalize(title_text)
                    index_pos = normalized_title.find('指数基金')
                    active_pos = normalized_title.find('主动基金')
                    # The deck title is explicitly index-led; mentions of active funds
                    # on comparison pages describe the benchmark/opponent, not subject.
                    if active_pos < 0 or index_pos < active_pos:
                        in_ocr = False
                # 分类描述的是“这一页”，PPT 文件标题只能增强页面证据，不能
                # 单独把整份演示文稿的所有页面强塞进同一个窄分类。
                title_only = in_title and path in TITLE_SAFE_PATHS
                if in_ocr or title_only:
                    confidence = .95 if in_title and in_ocr else (.88 if in_ocr else .68)
                    terms = pattern if isinstance(pattern, tuple) else (pattern,)
                    score = min(4, occurrence_count(ocr_text, terms[0]))
                    score += 2 * (len(terms) - 1)
                    score += 1 if in_title else 0
                    candidates.append((path, confidence, keyword, score))
                    break
        theme_candidates = [candidate for candidate in candidates if candidate[0].startswith('内容主题/')]

        # A page listing several products/assets is an overview, not six unrelated
        # narrow topics. Detect it explicitly before ranking narrow candidates.
        product_mentions = sum(contains(ocr_text, word) for word in
                               ('月薪宝', '365', '主动优选', '指数增强'))
        if product_mentions >= 3:
            product_words = [word for word in ('月薪宝', '365', '主动优选', '指数增强')
                             if contains(ocr_text, word)]
            theme_candidates = [candidate for candidate in theme_candidates
                                if not candidate[0].startswith('内容主题/投顾组合/')]
            theme_candidates.append(('内容主题/投顾组合/组合总览', .92,
                                     '+'.join(product_words), 8))
        if (contains(ocr_text, '大类资产估值表') or
                (contains(ocr_text, '四大类资产') and contains(ocr_text, '资产配置'))):
            overview_evidence = ('大类资产估值表' if contains(ocr_text, '大类资产估值表')
                                 else '四大类资产+资产配置')
            theme_candidates = [('内容主题/资产配置/多资产概览', .95,
                                 overview_evidence, 10)]

        # A specific index family is more informative than the generic index-fund
        # label. Keep the generic label only when no specific family matched.
        specific_index = [candidate for candidate in theme_candidates
                          if candidate[0].startswith('内容主题/指数基金/')
                          and not candidate[0].endswith('/指数基金基础')]
        if specific_index:
            theme_candidates = [candidate for candidate in theme_candidates
                                if not candidate[0].endswith('/指数基金基础')]

        # “指数增强基金”与“指数增强投顾组合”不是同一个分类。页面明确
        # 写出投顾组合时，只保留投顾产品分类，避免重复进入指数基金分类。
        if any(candidate[0] == '内容主题/投顾组合/指数增强'
               for candidate in theme_candidates):
            theme_candidates = [candidate for candidate in theme_candidates
                                if candidate[0] != '内容主题/指数基金/指数增强']

        # Keep at most two strongest page subjects. This prevents comparison tables
        # and overview slides from being copied into every category they mention.
        theme_candidates.sort(key=lambda candidate: (-candidate[3], candidate[0]))
        selected_themes = theme_candidates[:2]
        matched_paths = []
        for path, confidence, keyword, _score in selected_themes:
            conn.execute('INSERT INTO inbox_page_tags VALUES(?,?,?,?)',
                         (item_id, path, confidence, keyword))
            matched_paths.append(path)
        if not any(path.startswith('内容主题/') for path in matched_paths):
            if len(normalize(ocr_text)) < 15:
                fallback_path = '内容主题/待细分/文字信息不足'
            else:
                fallback_path = {
                    'ppt_jpegs': '内容主题/待细分/公募页面',
                    'private_jpegs': '内容主题/待细分/私募页面',
                    'speech_jpegs': '内容主题/待细分/对外演讲页面',
                }[source_group]
            conn.execute('INSERT INTO inbox_page_tags VALUES(?,?,?,?)',
                         (item_id, fallback_path, .4, ''))
            theme_fallback += 1
        tagged += 1

    # Conservative context fill: if the immediately preceding and following
    # pages of the same deck share one exact topic, fill only that gap. This
    # uses deck structure without copying a deck title onto every page.
    unclassified = conn.execute('''
        SELECT i.id,i.deck_key,i.page_number
        FROM inbox_items i JOIN inbox_page_tags t ON t.item_id=i.id
        WHERE t.tag_path LIKE '内容主题/待细分/%'
          AND i.page_number IS NOT NULL AND TRIM(COALESCE(i.deck_key,''))<>''
    ''').fetchall()
    neighbor_filled = 0
    for item_id, deck_key, page_number in unclassified:
        adjacent = conn.execute('''
            SELECT i.page_number,t.tag_path
            FROM inbox_items i JOIN inbox_page_tags t ON t.item_id=i.id
            WHERE i.deck_key=? AND i.page_number IN (?,?)
              AND t.tag_path LIKE '内容主题/%'
              AND t.tag_path NOT LIKE '内容主题/待细分/%'
        ''', (deck_key, page_number - 1, page_number + 1)).fetchall()
        by_page = {}
        for adjacent_page, tag_path in adjacent:
            by_page.setdefault(adjacent_page, set()).add(tag_path)
        shared = by_page.get(page_number - 1, set()) & by_page.get(page_number + 1, set())
        if len(shared) != 1:
            continue
        tag_path = next(iter(shared))
        conn.execute("DELETE FROM inbox_page_tags WHERE item_id=? AND tag_path LIKE '内容主题/待细分/%'",
                     (item_id,))
        conn.execute('INSERT INTO inbox_page_tags VALUES(?,?,?,?)',
                     (item_id, tag_path, .72, '相邻页主题一致'))
        neighbor_filled += 1
        theme_fallback -= 1
    conn.commit()
    assignments = conn.execute('SELECT COUNT(*) FROM inbox_page_tags').fetchone()[0]
    conn.close()
    return {'pages': tagged, 'assignments': assignments, 'theme_fallback': theme_fallback,
            'use_fallback': 0, 'neighbor_filled': neighbor_filled}


if __name__ == '__main__':
    print(json.dumps(classify_all(), ensure_ascii=False))
