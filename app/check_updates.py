"""
检测飞书PPT素材是否有更新
- 对比飞书JPEG文件的修改时间 vs 库里记录的 updated_at
- 有变化则标记 needs_update=1
运行方式：python3 check_updates.py
建议每天定时跑一次
"""
import sqlite3, subprocess, json, os, re, pickle, time
from datetime import datetime
from pathlib import Path

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
DB_PATH = "/Users/fanlili/Desktop/范丽丽./图片素材库/library.db"
JPEGDIR = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/ppt_jpegs")

with open(JPEGDIR / "ep_pages.pkl", "rb") as f:
    ep_pages = pickle.load(f)

def lark_api(path, params):
    r = subprocess.run(
        ["lark-cli", "api", "GET", path, "--params", json.dumps(params)],
        capture_output=True, text=True, env=LARK_ENV, timeout=30
    )
    try:
        return json.loads(r.stdout)
    except:
        return {}

def get_folder_files(folder_token):
    """返回 {filename: modified_time_str}"""
    result = {}
    page_token = None
    for _ in range(5):
        params = {"folder_token": folder_token, "page_size": 200}
        if page_token:
            params["page_token"] = page_token
        d = lark_api("/open-apis/drive/v1/files", params)
        for f in d.get("data", {}).get("files", []):
            ts = f.get("modified_time", "")
            if ts:
                dt = datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S")
                result[f["name"]] = dt
        page_token = d.get("data", {}).get("page_token")
        if not d.get("data", {}).get("has_more"):
            break
    return result

def parse_rep_episode(source_str):
    """从 source 取最新期号和页码"""
    pairs = re.findall(r'第(\d+)期第(\d+)页', source_str)
    if not pairs:
        # 兼容 '第X期 第Y页' 格式
        pairs = re.findall(r'第(\d+)期\s*第(\d+)页', source_str)
    if not pairs:
        return None, None
    # 取期号最大的
    pairs = [(int(e), int(p)) for e, p in pairs]
    return max(pairs, key=lambda x: x[0])

# ── 主流程 ──────────────────────────────────────────────────────────────
conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

# 取所有有飞书链接的PPT聚类资产
assets = conn.execute(
    "SELECT id, name, source, updated_at, remote_mtime FROM assets WHERE link != '' AND link IS NOT NULL"
).fetchall()

print(f"共 {len(assets)} 个资产需检测\n")

mtime_cache = {}  # jpeg_folder_token → {filename: mtime}
updated_count = 0
needs_update_count = 0

for i, asset in enumerate(assets, 1):
    ep_num, page_num = parse_rep_episode(asset['source'])
    if ep_num is None:
        continue

    ep_files = ep_pages.get(ep_num, [])
    if not ep_files:
        continue

    # 找目标 JPEG 的 folder token 和 filename
    jpeg_folder = None
    target_filename = None
    for token, filename, pnum, jfolder in ep_files:
        if pnum == page_num:
            jpeg_folder = jfolder
            target_filename = filename
            break
    if not jpeg_folder and ep_files:
        _, target_filename, _, jpeg_folder = ep_files[0]

    if not jpeg_folder:
        continue

    # 获取飞书文件修改时间（缓存）
    if jpeg_folder not in mtime_cache:
        print(f"  [{i}/{len(assets)}] 检测第{ep_num}期...", end=" ", flush=True)
        mtime_cache[jpeg_folder] = get_folder_files(jpeg_folder)
        time.sleep(0.2)
    else:
        print(f"  [{i}/{len(assets)}] 第{ep_num}期（缓存）", end=" ", flush=True)

    files_map = mtime_cache[jpeg_folder]
    remote_mtime = files_map.get(target_filename) or (next(iter(files_map.values())) if files_map else None)

    if not remote_mtime:
        print("→ 获取不到时间")
        continue

    # 对比
    local_mtime = asset['updated_at'] or ''
    prev_remote = asset['remote_mtime'] or ''

    if remote_mtime != prev_remote and remote_mtime > local_mtime:
        # 飞书有新版本
        conn.execute(
            "UPDATE assets SET needs_update=1, remote_mtime=? WHERE id=?",
            (remote_mtime, asset['id'])
        )
        print(f"→ ⚠️  有更新！{prev_remote or local_mtime} → {remote_mtime}  [{asset['name'][:20]}]")
        needs_update_count += 1
    else:
        # 最新，清除旧的 needs_update 标记
        conn.execute(
            "UPDATE assets SET needs_update=0, remote_mtime=? WHERE id=?",
            (remote_mtime, asset['id'])
        )
        print(f"→ ✅ 最新")
    updated_count += 1

conn.commit()
conn.close()

print(f"\n检测完成：共 {updated_count} 个，{needs_update_count} 个有更新")
