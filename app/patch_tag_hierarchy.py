"""
建立标签层级结构：
一级：指数、组合、钉大个人、其他
二级：现有标签归入对应父类
"""
import os, sqlite3, uuid

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library.db")
conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

# ── 1. 给 tags 表加 parent_id 字段 ────────────────────────────────────
try:
    cur.execute("ALTER TABLE tags ADD COLUMN parent_id TEXT DEFAULT NULL")
    conn.commit()
    print("✅ 已添加 parent_id 字段")
except Exception as e:
    print(f"parent_id 字段已存在: {e}")

# ── 2. 获取或创建4个一级分类 ──────────────────────────────────────────
def get_or_create(name):
    row = cur.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()
    if row:
        return row[0]
    tid = str(uuid.uuid4())
    cur.execute("INSERT INTO tags VALUES (?,?,NULL)", (tid, name))
    return tid

cat_ids = {
    "指数":    get_or_create("指数"),
    "组合":    get_or_create("组合"),
    "钉大个人": get_or_create("钉大个人"),
    "其他":    get_or_create("其他"),
}
conn.commit()
print("✅ 一级分类 ID:")
for k, v in cat_ids.items():
    print(f"   {k}: {v}")

# ── 3. 定义子标签归属 ─────────────────────────────────────────────────
# {一级分类名: [子标签名列表]}
HIERARCHY = {
    "指数": [
        "红利", "港股", "美股", "黄金", "债券",
        "价值", "成长", "价值策略", "成长价值", "策略指数",
        "现金流", "基本面", "指数分类", "指数地图", "指数直播常用",
        "大小盘", "风格轮动", "风格", "风格占比", "行业占比",
        "相关性", "盈利", "胜率", "利率", "国债收益率",
    ],
    "组合": [
        "主动优选", "主动基金", "指数增强",
        "月薪宝", "365", "90", "全球",
        "收益来源", "超额收益", "分散配置",
        "组合日报", "组合简介", "组合调仓",
    ],
    "钉大个人": [
        "星级", "今天几星", "估值表", "阈值表",
        "定投", "止盈", "调仓", "调仓再平衡", "微笑曲线",
        "牛熊信号", "危机清单", "市场底部", "熊市", "低估",
        "持有", "长期", "长期持有", "生命周期", "股债比例",
        "逆势投资", "收益风险",
        "头像", "logo", "title", "获奖", "跟投", "课程",
        "投顾费", "查询", "聚合页", "购买方式",
        "引导关注", "净申购", "小助手",
    ],
    "其他": [
        "常用图表", "常用图标", "常用页面", "直播PPT",
        "图片素材", "走势图", "二维码", "长图", "作品合集",
        "常用页面", "组合",   # 旧的纯"组合"标签归到其他（与父类重名，留着不删）
    ],
}

# ── 4. 将子标签的 parent_id 设置为对应父类 ───────────────────────────
updated = 0
not_found = []
for parent_name, children in HIERARCHY.items():
    parent_id = cat_ids[parent_name]
    for child_name in children:
        # 跳过与父类同名的情况（避免自引用）
        if child_name == parent_name:
            continue
        row = cur.execute("SELECT id FROM tags WHERE name=?", (child_name,)).fetchone()
        if row:
            cur.execute("UPDATE tags SET parent_id=? WHERE id=?", (parent_id, row[0]))
            updated += 1
        else:
            not_found.append(f"{parent_name}→{child_name}")

conn.commit()
print(f"\n✅ 已设置 {updated} 个子标签的 parent_id")
if not_found:
    print(f"⚠️  以下子标签在DB中不存在（跳过）:")
    for s in not_found:
        print(f"   {s}")

# ── 5. 验证：打印树结构 ───────────────────────────────────────────────
print("\n── 当前标签树结构 ──")
for cat_name, cat_id in cat_ids.items():
    children = cur.execute(
        "SELECT name FROM tags WHERE parent_id=? ORDER BY name", (cat_id,)
    ).fetchall()
    print(f"\n[{cat_name}] ({len(children)}个子标签)")
    for c in children:
        print(f"  ├─ {c[0]}")

# 未分类标签
uncat = cur.execute(
    "SELECT name FROM tags WHERE parent_id IS NULL AND name NOT IN (?,?,?,?)",
    tuple(cat_ids.keys())
).fetchall()
if uncat:
    print(f"\n[未分类] ({len(uncat)}个)")
    for c in uncat:
        print(f"  ├─ {c[0]}")

conn.close()
print("\n完成!")
