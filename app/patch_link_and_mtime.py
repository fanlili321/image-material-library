"""
修复178个PPT聚类资产的：
1. link字段 → 飞书PPT文件夹链接
2. updated_at → JPEG文件实际修改时间（飞书API）
"""
import sqlite3, subprocess, json, os, re, pickle, time
from datetime import datetime
from pathlib import Path

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
DB_PATH = "/Users/fanlili/Desktop/范丽丽./图片素材库/library.db"
JPEGDIR = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/ppt_jpegs")
FEISHU_BASE = "https://epndqwwg0a.feishu.cn/drive/folder"

# ep_num → (folder_token, ep_name)
EPISODES = {
    357: ("BU5xfINevlit3sdymQCc8JMGnCf", "第357期"),
    358: ("KBZofAJPjlPCJ1dDeAecAhXmnhd", "第358期"),
    359: ("OQRIfgoe2lv2fZdkmD0ctj4wnle", "第359期"),
    360: ("ZvHifvMmdlXAfbdgAXecgNtGn1f", "第360期"),
    361: ("YNGTfbZLYlWCOtdBKI4c2ME2nNh", "第361期"),
    362: ("TRSDf1J2MlE8j1dxstkcb0PknZd", "第362期"),
    363: ("D4hWfxxGilMktRdQ3CWcURt6nvh", "第363期"),
    364: ("SFk4fnpgYlda16diM8icIOuGnPe", "第364期"),
    365: ("Mjzhf887ll6IhQdGNQQchioHnkd", "第365期"),
    366: ("UhSzfNUW5lOAiWdlr34ckrnmnrf", "第366期"),
    367: ("OvTZf6O6SlUCCYdF8B5cgdXPnaf", "第367期"),
    368: ("HSNNfSoqKl7cm3dRWg8c25xqnoh", "第368期"),
    369: ("DG0SfBM2JlbTcMd6zY9cI8DLnKg", "第369期"),
    370: ("F7qWfjHgVlHKtPd4MxbcusaTnof", "第370期"),
    371: ("M4PofesymlzRxWdIkC5cGvZ0nuc", "第371期"),
    372: ("MtaZf9nbjlKQTidzJjYcyEy7nOf", "第372期"),
    373: ("XwiJfcevBlmyixdrRxncrhLvnbc", "第373期"),
    374: ("UEXofQrRelXxVQdvdw0ceTRanqf", "第374期"),
    375: ("Itjef5SLUl6LqwdPTEScXdvknvb", "第375期"),
    376: ("WAh2ff4Salq1Cfdc4FvcK8vtnDe", "第376期"),
    377: ("KynJfK2lGl7u7GdyC5Jcmr3Wnpb", "第377期"),
    378: ("VsNjfdCzDlQdqhd03tycarR5nag", "第378期"),
    379: ("HfatfHVvKlsBudd8Bo3cdrAznKh", "第379期"),
    380: ("Qsj8fdw3klDZ2Fdpd3wcXjXTnAf", "第380期"),
    381: ("TLpFf01yulWCesd33WQclULtnjh", "第381期"),
    382: ("P2f0fNJ4ylYuUJdTM3Xc6hFfnPb", "第382期"),
    383: ("TuzIflgtalCSpqdFm6FcGuSrnFc", "第383期"),
    384: ("PoLhffpMTlWxdZdk8fFcgUZfnld", "第384期"),
    385: ("J4mgfIzJql3Ta7dLnTjc8IQMnye", "第385期"),
    386: ("YZkLfeVhblKIAvd71egcdEiynsf", "第386期"),
    387: ("TgUrfBeG0lpNlads2xicD0kbnhd", "第387期"),
    388: ("Jowjf2NqflSKWCdoHIGcLKkAndg", "第388期"),
    389: ("DhcrfkVzKl4qlvd4NRkc57kFnEc", "第389期"),
    390: ("I85XfhSnFl1PjIdIPU9czGBcnag", "第390期"),
    391: ("AjeQfXwP6lgFkidLtxOczZ9xn5d", "第391期"),
    392: ("WkWnffIt4l1i0edawLncOSg5n3d", "第392期"),
    393: ("MFWuf5Nayl9rMmd4p0WcK8dUnPd", "第393期"),
    394: ("SuBkfh0DTlbhXWd3waFcexnVnEc", "第394期"),
    395: ("ZZiKf59aclLSEUd02M9c7HuHngz", "第395期"),
    396: ("OpsnfEzXmlEBa5dMDec8Zwanab", "第396期"),
    397: ("Au0Gfpj3JlEDapdveeMcW4HOnef", "第397期"),
    398: ("RXN3fNeLNlowi2dnRB6c6gwln1f", "第398期"),
    399: ("BvjwfUiPflkumjdXZKrcqxHKnRc", "第399期"),
    400: ("MoF0fJRbOlKrLSdpd4ccbYqanAf", "第400期"),
    401: ("NwQZf3va9lZz2zdOYgxcMKAPnde", "第401期"),
    402: ("FP9wfhxvElq10bdZIUxcSscOnJg", "第402期"),
    403: ("CZWDfmlLhlPN27dQKaxcmnpKn2w", "第403期"),
    404: ("Gmrffc1IBl3UPfdna2lcHtW6nBg", "第404期"),
    405: ("KNNcfOspmlXSYldTiweciwRfnBf", "第405期"),
    406: ("YBnofHhpLlMqZvdP7AJcavZ5nHh", "第406期"),
    407: ("BYdWfMOWqloX4GdSHYfcl3cvnce", "第407期"),
    408: ("Wflgf5GYNlKMHXdfJEeceYCUnYf", "第408期"),
    409: ("NtPKfqRNildfcAdDiZZcehxfn1R", "第409期"),
    410: ("UhlOfYjkxlImQKdkg1PccsELnf0", "第410期"),
    411: ("J258fKt4Nl8ecjdPjWBcIOB5nWg", "第411期"),
    412: ("E6uzfHFaAljeUGdM3Avc9iF7nmh", "第412期"),
    413: ("Dz9Qf5xJ6lPA8RdiOQBcEJX5noh", "第413期"),
    414: ("RGpSfNDOHl8ApNd5ELDcE935nxh", "第414期"),
    415: ("RX7KfjfB1llwwwdzI07cEpqtndh", "第415期"),
    416: ("G05tfzCeAlUwbDdGpdbcKtfvnqb", "第416期"),
    417: ("HhGdfo4Mfl0xuWd0Cg7cFrT6npb", "第417期"),
    418: ("DWW8fyigSlQX4BdGaMOcliSLnDg", "第418期"),
    419: ("Ijc3fVzSAltHdMdgCtFcniu0nMc", "第419期"),
    420: ("Eh0TfGynLlPbMPdrhiQcp9h0n4c", "第420期"),
    421: ("ZnTSfjsNBlzo4wdWrjAcmArUn3f", "第421期"),
    422: ("MG7JfIhpilJ5ZSdpMc9cvzeSnwg", "第422期"),
    423: ("Xt4Tf9ncsl6P7ndau9gcohpEnXd", "第423期"),
    424: ("VmsufjDr4lqIOfdfgP4cC0LxnFh", "第424期"),
    425: ("Ffu4fgt4HlEGBodicDvcojrfnOg", "第425期"),
    426: ("WBFEfNzB9l7O7edQjGuchqcfnKg", "第426期"),
    427: ("IatPfx5iMlnEoUdn6j4cU3tNnie", "第427期"),
    428: ("QdZOfjWCAlDJvJdPrpbcbTrrn8e", "第428期"),
    429: ("RQ4CfpuwvlhzgAddLf4cGg9mnge", "第429期"),
    430: ("RXZPfnRcJl7dyKdiLJrcqeeZnUc", "第430期"),
    431: ("QuJefsyFRlQJA3dyW9ccHneXnWf", "第431期"),
    432: ("BPm4flQCWlDxoTdtearcycsMn3d", "第432期"),
    433: ("Rbihf3IqVlx6xkdst14c6LqznHd", "第433期"),
    434: ("UQphfgASCldGbRdEcrdc4stAnHg", "第434期"),
    435: ("ELX3fuv9clw6hHdRfFkcmHqOntf", "第435期"),
    436: ("GSTafW0KClHz25dtqUtcgAvOnDN", "第436期"),
    437: ("EwSff0e7klSNKCd6EBCcsNF4nuk", "第437期"),
    438: ("Kg3FfdjGFlnnRUdrfpIcDg07nNf", "第438期"),
    439: ("Bosgfw5nvlJhOpdRI9YcnPPunGc", "第439期"),
    440: ("WgWDfLPsblQUhldcGE9csuCVnGr", "第440期"),
    441: ("PS90fvWscle64RdfFA5cCLMFnLb", "第441期"),
    442: ("W5Nufgxwyl6CZadWv0fcNLOlncc", "第442期"),
    443: ("WZqbfLKHtlsjDBdWYLKclk5unFx", "第443期"),
    444: ("KJOlfyLjclSDyidUUh2czbXVnMh", "第444期"),
    445: ("VaJrfWcbulj3ytdPOjsc9t9wnbc", "第445期"),
    446: ("N9XsfJtFUlymg1dDOFXcnJ3Rnlc", "第446期"),
    447: ("U8dvfI7VBlHGLRdzi2YcGsVmnZc", "第447期"),
    448: ("FVCTfc6yTlzQz5dqG3kcaorfnqh", "第448期"),
    449: ("ZqYzfaPKWlXPo9dIqAfcBRixnTE", "第449期"),
    450: ("Zn69fc90LlawzKdmMmNcgxobnlg", "第450期"),
    451: ("C1KDfYEfVleiOBdibUCcKVrXnoe", "第451期"),
    452: ("MmaJfdeEQljng5dmDb7cvwCKnxg", "第452期"),
    453: ("SlnzfesE3lgf1zdqhrPcW5nlnvf", "第453期"),
    454: ("Mck5f7Kd5lUZUQd1UlwcGw5inLg", "第454期"),
    455: ("ENsGf38MblajDvd5fwBcIdcJn9g", "第455期"),
    456: ("QaOVf1G4olbEezd9NIpcp85vngh", "第456期"),
    457: ("G0lVf76KslzU0ydQHvcchJp5n8c", "第457期"),
}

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
        files = d.get("data", {}).get("files", [])
        for f in files:
            ts = f.get("modified_time", "")
            if ts:
                dt = datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S")
                result[f["name"]] = dt
        page_token = d.get("data", {}).get("page_token")
        if not d.get("data", {}).get("has_more"):
            break
    return result

# ── 加载 ep_pages ──────────────────────────────────────────────────────
with open(JPEGDIR / "ep_pages.pkl", "rb") as f:
    ep_pages = pickle.load(f)

# ── 1. 给 assets 表加 link 字段 ──────────────────────────────────────
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
try:
    cur.execute("ALTER TABLE assets ADD COLUMN link TEXT DEFAULT ''")
    conn.commit()
    print("✅ 已添加 link 字段")
except Exception as e:
    print(f"link 字段可能已存在: {e}")

# ── 2. 取所有 PPT 聚类资产（source 含"第X期第Y页"格式）──────────────
cur.execute("SELECT id, name, source, updated_at FROM assets WHERE source LIKE '%期第%页%'")
ppt_assets = cur.fetchall()
print(f"找到 {len(ppt_assets)} 个PPT聚类资产")

# ── 3. 解析 source → 提取最新期号 → 构造飞书链接 ───────────────────
def parse_episodes(source_str):
    """从 '第357期第1页、第360期第1页...' 提取所有期号"""
    nums = re.findall(r'第(\d+)期第\d+页', source_str)
    return [int(n) for n in nums]

def parse_pages(source_str):
    """从 source 提取 [(ep_num, page_num), ...]"""
    pairs = re.findall(r'第(\d+)期第(\d+)页', source_str)
    return [(int(e), int(p)) for e, p in pairs]

# ── 4. 按最新期批量获取修改时间（缓存，减少API调用）──────────────────
mtime_cache = {}  # (ep_num, jpeg_folder_token) → {filename: mtime}

updated = 0
failed_mtime = 0

for asset_id, name, source, cur_updated_at in ppt_assets:
    eps = parse_episodes(source)
    if not eps:
        print(f"  ⚠️  无法解析期号: {source[:50]}")
        continue

    # 最新期作为代表（最大期号）
    rep_ep = max(eps)
    ep_info = EPISODES.get(rep_ep)
    if not ep_info:
        print(f"  ⚠️  找不到期号 {rep_ep} 的 folder token")
        continue

    ep_folder_token, _ = ep_info
    feishu_url = f"{FEISHU_BASE}/{ep_folder_token}"

    # 找 JPEG 修改时间
    pages = parse_pages(source)
    # 找 rep_ep 对应的 page_num
    rep_page = next((p for e, p in pages if e == rep_ep), None)
    if rep_page is None:
        rep_page = pages[-1][1] if pages else 1

    # 从 ep_pages 找 jpeg_folder_token
    ep_files = ep_pages.get(rep_ep, [])
    jpeg_folder = None
    target_filename = None
    for token, filename, page_num, jfolder in ep_files:
        if page_num == rep_page:
            jpeg_folder = jfolder
            target_filename = filename
            break
    if jpeg_folder is None and ep_files:
        _, target_filename, _, jpeg_folder = ep_files[0]

    # 获取文件修改时间
    mtime_str = None
    if jpeg_folder:
        if jpeg_folder not in mtime_cache:
            print(f"  🔍 获取第{rep_ep}期JPEG文件夹目录...", flush=True)
            mtime_cache[jpeg_folder] = get_folder_files(jpeg_folder)
            time.sleep(0.3)
        files_map = mtime_cache[jpeg_folder]
        if target_filename and target_filename in files_map:
            mtime_str = files_map[target_filename]
        elif files_map:
            # 用文件夹中任意一个文件的时间
            mtime_str = next(iter(files_map.values()))

    if not mtime_str:
        failed_mtime += 1

    # 更新 DB
    if mtime_str:
        cur.execute(
            "UPDATE assets SET link=?, updated_at=? WHERE id=?",
            (feishu_url, mtime_str, asset_id)
        )
    else:
        cur.execute(
            "UPDATE assets SET link=? WHERE id=?",
            (feishu_url, asset_id)
        )
    updated += 1

conn.commit()
conn.close()

print(f"\n✅ 完成! 更新 {updated} 个资产")
print(f"   修改时间获取失败: {failed_mtime} 个（已填飞书链接，时间保留原值）")
