#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把图片素材库 library.db 导出为静态 HTML 网页（无需 Python 服务，双击即开）。"""
import sqlite3, json, os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(_ROOT, 'library.db')
OUT = os.path.join(_ROOT, '图片素材库-静态版.html')

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

# --- 标签 ---
tags = {}
cur.execute("SELECT id, name, parent_id FROM tags")
for r in cur.fetchall():
    tags[r['id']] = {'name': r['name'], 'parent_id': r['parent_id']}

def tag_path(tag_id):
    parts, seen, tid = [], set(), tag_id
    while tid and tid in tags and tid not in seen:
        seen.add(tid)
        parts.append(tags[tid]['name'])
        tid = tags[tid]['parent_id']
    return '/'.join(reversed(parts))

def tag_root(tag_id):
    # 返回最顶层根标签名
    tid, last = tag_id, tag_id
    seen = set()
    while tid and tid in tags and tid not in seen:
        seen.add(tid)
        last = tid
        tid = tags[tid]['parent_id']
    return tags[last]['name'] if last in tags else '其他'

# --- 素材 ---
assets = []
cur.execute("SELECT * FROM assets WHERE deleted_at IS NULL")
for r in cur.fetchall():
    aid = r['id']
    atags = []
    roots = set()
    cur.execute("SELECT tag_id FROM asset_tags WHERE asset_id=?", (aid,))
    for tr in cur.fetchall():
        atags.append(tag_path(tr['tag_id']))
        roots.add(tag_root(tr['tag_id']))
    img = ''
    cur.execute("SELECT filename FROM versions WHERE asset_id=? AND is_current=1 LIMIT 1", (aid,))
    v = cur.fetchone()
    if v:
        img = 'static/uploads/' + v['filename']
    assets.append({
        'name': r['name'] or '',
        'description': r['description'] or '',
        'source': r['source'] or '',
        'link': r['link'] or '',
        'tags': atags,
        'roots': sorted(roots),
        'img': img,
    })

# 按名称排序
assets.sort(key=lambda x: x['name'])

# 根分类汇总
roots_all = sorted({k for a in assets for k in a['roots']})

data_json = json.dumps(assets, ensure_ascii=False)

html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>图片素材库 · 静态版</title>
<style>
:root {
  --bg: #f7f8fa; --card: #ffffff; --border: #e5e7eb;
  --text: #1f2937; --muted: #6b7280; --accent: #c8352b;
  --chip: #f0f2f5; --chip-active: #c8352b; --chip-active-txt: #fff;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }
header { position: sticky; top: 0; z-index: 10; background: var(--bg); border-bottom: 1px solid var(--border); padding: 16px 24px; }
.header-row { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
h1 { font-size: 18px; font-weight: 700; }
.count { color: var(--muted); font-size: 13px; }
#search { flex: 1; min-width: 240px; padding: 10px 14px; border: 1px solid var(--border); border-radius: 8px; font-size: 14px; background: #fff; outline: none; }
#search:focus { border-color: var(--accent); }
.filters { padding: 10px 24px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.filter-label { font-size: 12px; color: var(--muted); }
.chip { padding: 6px 13px; border-radius: 999px; background: var(--chip); border: 1px solid var(--border); cursor: pointer; font-size: 13px; user-select: none; white-space: nowrap; }
.chip.active { background: var(--chip-active); color: var(--chip-active-txt); border-color: var(--chip-active); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px; padding: 16px 24px 40px; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; cursor: pointer; transition: box-shadow .15s, transform .15s; display: flex; flex-direction: column; }
.card:hover { box-shadow: 0 6px 20px rgba(0,0,0,.08); transform: translateY(-2px); }
.thumb { width: 100%; aspect-ratio: 4/3; background: #eef0f3; object-fit: cover; display: block; }
.thumb.placeholder { display: flex; align-items: center; justify-content: center; color: #b0b6bf; font-size: 13px; }
.card-body { padding: 10px 12px 12px; display: flex; flex-direction: column; gap: 6px; flex: 1; }
.card-name { font-size: 14px; font-weight: 600; line-height: 1.35; }
.card-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.tag { font-size: 11px; color: var(--muted); background: #f3f4f6; padding: 2px 8px; border-radius: 4px; }
.empty { padding: 60px; text-align: center; color: var(--muted); }
#lightbox { position: fixed; inset: 0; background: rgba(0,0,0,.85); display: none; align-items: center; justify-content: center; z-index: 100; flex-direction: column; gap: 14px; padding: 24px; }
#lightbox.open { display: flex; }
#lightbox img { max-width: 90vw; max-height: 78vh; border-radius: 8px; background: #fff; }
#lightbox .meta { color: #e5e7eb; font-size: 14px; text-align: center; max-width: 80vw; }
#lightbox .close { position: absolute; top: 18px; right: 24px; color: #fff; font-size: 32px; cursor: pointer; line-height: 1; }
</style>
</head>
<body>
<header>
  <div class="header-row">
    <h1>图片素材库</h1>
    <span class="count" id="count"></span>
    <input id="search" type="text" placeholder="搜索素材名称 / 标签 / 来源…">
  </div>
</header>
<div class="filters" id="filters">
  <span class="filter-label">分类：</span>
  <span class="chip active" data-root="">全部</span>
</div>
<div class="grid" id="grid"></div>
<div class="empty" id="empty" style="display:none">没有匹配的素材</div>

<div id="lightbox">
  <span class="close" id="lb-close">&times;</span>
  <img id="lb-img" src="" alt="">
  <div class="meta" id="lb-meta"></div>
</div>

<script>
const DATA = __DATA__;
const ROOTS = __ROOTS__;
let curSearch = '';
let curRoot = '';

const grid = document.getElementById('grid');
const empty = document.getElementById('empty');
const countEl = document.getElementById('count');
const filtersEl = document.getElementById('filters');

function esc(s){ return s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

function render(){
  const q = curSearch.trim().toLowerCase();
  const list = DATA.filter(a => {
    if (curRoot && !a.roots.includes(curRoot)) return false;
    if (!q) return true;
    const hay = (a.name + ' ' + a.description + ' ' + a.source + ' ' + a.tags.join(' ')).toLowerCase();
    return hay.includes(q);
  });
  countEl.textContent = '共 ' + list.length + ' / ' + DATA.length + ' 条素材';
  if (!list.length){ grid.innerHTML=''; empty.style.display='block'; return; }
  empty.style.display='none';
  grid.innerHTML = list.map(a => {
    const thumb = a.img
      ? `<img class="thumb" loading="lazy" src="${esc(a.img)}" alt="${esc(a.name)}" onerror="this.outerHTML='<div class=\\'thumb placeholder\\'>无图</div>'">`
      : `<div class="thumb placeholder">无图</div>`;
    const tags = a.tags.slice(0,5).map(t => `<span class="tag">${esc(t)}</span>`).join('');
    const data = esc(JSON.stringify(a));
    return `<div class="card" data-json="${data}">${thumb}<div class="card-body"><div class="card-name">${esc(a.name)}</div><div class="card-tags">${tags}</div></div></div>`;
  }).join('');
  // 绑定点击放大
  grid.querySelectorAll('.card').forEach(c => {
    c.addEventListener('click', () => {
      const a = JSON.parse(c.getAttribute('data-json'));
      document.getElementById('lb-img').src = a.img || '';
      document.getElementById('lb-meta').innerHTML = `<b>${esc(a.name)}</b><br>${esc(a.tags.join(' · '))}<br>${esc(a.source)}`;
      document.getElementById('lightbox').classList.add('open');
    });
  });
}

// 根分类 chips
ROOTS.forEach(r => {
  const c = document.createElement('span');
  c.className = 'chip'; c.dataset.root = r; c.textContent = r;
  c.addEventListener('click', () => {
    curRoot = c.dataset.root;
    filtersEl.querySelectorAll('.chip[data-root]').forEach(x => x.classList.toggle('active', x.dataset.root === curRoot));
    render();
  });
  filtersEl.appendChild(c);
});

document.getElementById('search').addEventListener('input', e => { curSearch = e.target.value; render(); });
document.getElementById('lb-close').addEventListener('click', () => document.getElementById('lightbox').classList.remove('open'));
document.getElementById('lightbox').addEventListener('click', e => { if (e.target.id === 'lightbox') e.target.classList.remove('open'); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.getElementById('lightbox').classList.remove('open'); });

render();
</script>
</body>
</html>
"""

html_doc = html_doc.replace('__DATA__', data_json).replace('__ROOTS__', json.dumps(roots_all, ensure_ascii=False))

with open(OUT, 'w', encoding='utf-8') as f:
    f.write(html_doc)

print('OK 生成完成:', OUT)
print('素材条数:', len(assets), '| 根分类:', roots_all)
