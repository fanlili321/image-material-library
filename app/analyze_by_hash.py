"""
用感知哈希对比各期PPT页面，找使用频率>=3的页面
策略：
1. 获取所有期的JPEG子文件夹 token
2. 列出每期 JPEG 文件（API调用，不下载）
3. 批量下载所有 JPEG（分批，失败重试）
4. 计算每页 phash
5. 聚类相似哈希（距离<=8），找出现在3+期的页面
6. 每组只保留最新期的JPEG做代表，记录所有出处
"""
import subprocess, json, os, sys, time, pickle
from collections import defaultdict
from pathlib import Path
import imagehash
from PIL import Image

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
JPEGDIR = Path("/tmp/ppt_jpegs")
JPEGDIR.mkdir(exist_ok=True)

EPISODES = [
    (357, "BU5xfINevlit3sdymQCc8JMGnCf"), (358, "KBZofAJPjlPCJ1dDeAecAhXmnhd"),
    (359, "OQRIfgoe2lv2fZdkmD0ctj4wnle"), (360, "ZvHifvMmdlXAfbdgAXecgNtGn1f"),
    (361, "YNGTfbZLYlWCOtdBKI4c2ME2nNh"), (362, "TRSDf1J2MlE8j1dxstkcb0PknZd"),
    (363, "D4hWfxxGilMktRdQ3CWcURt6nvh"), (364, "SFk4fnpgYlda16diM8icIOuGnPe"),
    (365, "Mjzhf887ll6IhQdGNQQchioHnkd"), (366, "UhSzfNUW5lOAiWdlr34ckrnmnrf"),
    (367, "OvTZf6O6SlUCCYdF8B5cgdXPnaf"), (368, "HSNNfSoqKl7cm3dRWg8c25xqnoh"),
    (369, "DG0SfBM2JlbTcMd6zY9cI8DLnKg"), (370, "F7qWfjHgVlHKtPd4MxbcusaTnof"),
    (371, "M4PofesymlzRxWdIkC5cGvZ0nuc"), (372, "MtaZf9nbjlKQTidzJjYcyEy7nOf"),
    (373, "XwiJfcevBlmyixdrRxncrhLvnbc"), (374, "UEXofQrRelXxVQdvdw0ceTRanqf"),
    (375, "Itjef5SLUl6LqwdPTEScXdvknvb"), (376, "WAh2ff4Salq1Cfdc4FvcK8vtnDe"),
    (377, "KynJfK2lGl7u7GdyC5Jcmr3Wnpb"), (378, "VsNjfdCzDlQdqhd03tycarR5nag"),
    (379, "HfatfHVvKlsBudd8Bo3cdrAznKh"), (380, "Qsj8fdw3klDZ2Fdpd3wcXjXTnAf"),
    (381, "TLpFf01yulWCesd33WQclULtnjh"), (382, "P2f0fNJ4ylYuUJdTM3Xc6hFfnPb"),
    (383, "TuzIflgtalCSpqdFm6FcGuSrnFc"), (384, "PoLhffpMTlWxdZdk8fFcgUZfnld"),
    (385, "J4mgfIzJql3Ta7dLnTjc8IQMnye"), (386, "YZkLfeVhblKIAvd71egcdEiynsf"),
    (387, "TgUrfBeG0lpNlads2xicD0kbnhd"), (388, "Jowjf2NqflSKWCdoHIGcLKkAndg"),
    (389, "DhcrfkVzKl4qlvd4NRkc57kFnEc"), (390, "I85XfhSnFl1PjIdIPU9czGBcnag"),
    (391, "AjeQfXwP6lgFkidLtxOczZ9xn5d"), (392, "WkWnffIt4l1i0edawLncOSg5n3d"),
    (393, "MFWuf5Nayl9rMmd4p0WcK8dUnPd"), (394, "SuBkfh0DTlbhXWd3waFcexnVnEc"),
    (395, "ZZiKf59aclLSEUd02M9c7HuHngz"), (396, "OpsnfEzXmlEBa5dMDdec8Zwanab"),
    (397, "Au0Gfpj3JlEDapdveeMcW4HOnef"), (398, "RXN3fNeLNlowi2dnRB6c6gwln1f"),
    (399, "BvjwfUiPflkumjdXZKrcqxHKnRc"), (400, "MoF0fJRbOlKrLSdpd4ccbYqanAf"),
    (401, "NwQZf3va9lZz2zdOYgxcMKAPnde"), (402, "FP9wfhxvElq10bdZIUxcSscOnJg"),
    (403, "CZWDfmlLhlPN27dQKaxcmnpKn2w"), (404, "Gmrffc1IBl3UPfdna2lcHtW6nBg"),
    (405, "KNNcfOspmlXSYldTiweciwRfnBf"), (406, "YBnofHhpLlMqZvdP7AJcavZ5nHh"),
    (407, "BYdWfMOWqloX4GdSHYfcl3cvnce"), (408, "Wflgf5GYNlKMHXdfJEeceYCUnYf"),
    (409, "NtPKfqRNildfcAdDiZZcehxfn1R"), (410, "UhlOfYjkxlImQKdkg1PccsELnf0"),
    (411, "J258fKt4Nl8ecjdPjWBcIOB5nWg"), (412, "E6uzfHFaAljeUGdM3Avc9iF7nmh"),
    (413, "Dz9Qf5xJ6lPA8RdiOQBcEJX5noh"), (414, "RGpSfNDOHl8ApNd5ELDcE935nxh"),
    (415, "RX7KfjfB1llwwwdzI07cEpqtndh"), (416, "G05tfzCeAlUwbDdGpdbcKtfvnqb"),
    (417, "HhGdfo4Mfl0xuWd0Cg7cFrT6npb"), (418, "DWW8fyigSlQX4BdGaMOcliSLnDg"),
    (419, "Ijc3fVzSAltHdMdgCtFcniu0nMc"), (420, "Eh0TfGynLlPbMPdrhiQcp9h0n4c"),
    (421, "ZnTSfjsNBlzo4wdWrjAcmArUn3f"), (422, "MG7JfIhpilJ5ZSdpMc9cvzeSnwg"),
    (423, "Xt4Tf9ncsl6P7ndau9gcohpEnXd"), (424, "VmsufjDr4lqIOfdfgP4cC0LxnFh"),
    (425, "Ffu4fgt4HlEGBodicDvcojrfnOg"), (426, "WBFEfNzB9l7O7edQjGuchqcfnKg"),
    (427, "IatPfx5iMlnEoUdn6j4cU3tNnie"), (428, "QdZOfjWCAlDJvJdPrpbcbTrrn8e"),
    (429, "RQ4CfpuwvlhzgAddLf4cGg9mnge"), (430, "RXZPfnRcJl7dyKdiLJrcqeeZnUc"),
    (431, "QuJefsyFRlQJA3dyW9ccHneXnWf"), (432, "BPm4flQCWlDxoTdtearcycsMn3d"),
    (433, "Rbihf3IqVlx6xkdst14c6LqznHd"), (434, "UQphfgASCldGbRdEcrdc4stAnHg"),
    (435, "ELX3fuv9clw6hHdRfFkcmHqOntf"), (436, "GSTafW0KClHz25dtqUtcgAvOnDN"),
    (437, "EwSff0e7klSNKCd6EBCcsNF4nuk"), (438, "Kg3FfdjGFlnnRUdrfpIcDg07nNf"),
    (439, "Bosgfw5nvlJhOpdRI9YcnPPunGc"), (440, "WgWDfLPsblQUhldcGE9csuCVnGr"),
    (441, "PS90fvWscle64RdfFA5cCLMFnLb"), (442, "W5Nufgxwyl6CZadWv0fcNLOlncc"),
    (443, "WZqbfLKHtlsjDBdWYLKclk5unFx"), (444, "KJOlfyLjclSDyidUUh2czbXVnMh"),
    (445, "VaJrfWcbulj3ytdPOjsc9t9wnbc"), (446, "N9XsfJtFUlymg1dDOFXcnJ3Rnlc"),
    (447, "U8dvfI7VBlHGLRdzi2YcGsVmnZc"), (448, "FVCTfc6yTlzQz5dqG3kcaorfnqh"),
    (449, "ZqYzfaPKWlXPo9dIqAfcBRixnTE"), (450, "Zn69fc90LlawzKdmMmNcgxobnlg"),
    (451, "C1KDfYEfVleiOBdibUCcKVrXnoe"), (452, "MmaJfdeEQljng5dmDb7cvwCKnxg"),
    (453, "SlnzfesE3lgf1zdqhrPcW5nlnvf"), (454, "Mck5f7Kd5lUZUQd1UlwcGw5inLg"),
    (455, "ENsGf38MblajDvd5fwBcIdcJn9g"), (456, "QaOVf1G4olbEezd9NIpcp85vngh"),
    (457, "G0lVf76KslzU0ydQHvcchJp5n8c"),
]

def lark_api(path, params):
    r = subprocess.run(
        ["lark-cli", "api", "GET", path, "--params", json.dumps(params)],
        capture_output=True, text=True, env=LARK_ENV
    )
    try:
        return json.loads(r.stdout)
    except:
        return {}

def get_jpeg_subfolder(folder_token):
    d = lark_api("/open-apis/drive/v1/files", {"folder_token": folder_token, "page_size": 20})
    for f in d.get("data", {}).get("files", []):
        if f.get("type") == "folder":
            return f["token"]
    return None

def list_jpegs(folder_token):
    """返回 [(token, filename, page_num)] 列表"""
    pages = []
    d = lark_api("/open-apis/drive/v1/files", {"folder_token": folder_token, "page_size": 100})
    for f in d.get("data", {}).get("files", []):
        name = f.get("name", "")
        if name.endswith(".jpeg") or name.endswith(".jpg"):
            # 文件名格式: 标题.NNN.jpeg
            parts = name.rsplit(".", 2)
            if len(parts) >= 2:
                try:
                    page_num = int(parts[-2])
                    pages.append((f["token"], name, page_num))
                except:
                    pass
    return sorted(pages, key=lambda x: x[2])

def download_jpeg(token, dest_path):
    if dest_path.exists() and dest_path.stat().st_size > 1000:
        return True
    r = subprocess.run(
        ["lark-cli", "drive", "+download", "--file-token", token, "--output", dest_path.name],
        capture_output=True, text=True, cwd=str(dest_path.parent), env=LARK_ENV
    )
    return dest_path.exists() and dest_path.stat().st_size > 1000

# ── Phase 1: 获取所有期的JPEG文件列表 ───────────────────────────────
print("Phase 1: 获取各期JPEG文件列表...")
cache_file = JPEGDIR / "ep_pages.pkl"

if cache_file.exists():
    with open(cache_file, "rb") as f:
        ep_pages = pickle.load(f)
    print(f"  从缓存加载，共 {len(ep_pages)} 期")
else:
    ep_pages = {}  # ep_num -> [(token, filename, page_num)]
    for i, (ep_num, folder_token) in enumerate(EPISODES, 1):
        jpeg_folder = get_jpeg_subfolder(folder_token)
        if not jpeg_folder:
            print(f"  [{i:3}/{len(EPISODES)}] 第{ep_num}期 ⚠️ 无JPEG子文件夹")
            ep_pages[ep_num] = []
            continue
        pages = list_jpegs(jpeg_folder)
        ep_pages[ep_num] = pages
        print(f"  [{i:3}/{len(EPISODES)}] 第{ep_num}期 {len(pages)}页", flush=True)
        time.sleep(0.05)
    with open(cache_file, "wb") as f:
        pickle.dump(ep_pages, f)

total_pages = sum(len(v) for v in ep_pages.values())
print(f"\n共 {total_pages} 页需要处理")

# ── Phase 2: 下载 JPEG 并计算哈希 ────────────────────────────────────
print("\nPhase 2: 下载JPEG并计算哈希...")
hash_cache_file = JPEGDIR / "hashes.pkl"

if hash_cache_file.exists():
    with open(hash_cache_file, "rb") as f:
        all_hashes = pickle.load(f)
    print(f"  从缓存加载哈希，共 {len(all_hashes)} 条")
else:
    all_hashes = {}  # (ep_num, page_num) -> phash

total = sum(len(v) for v in ep_pages.values())
done = 0
failed = 0

for ep_num, pages in ep_pages.items():
    ep_dir = JPEGDIR / f"ep{ep_num}"
    ep_dir.mkdir(exist_ok=True)
    for token, filename, page_num, *_ in pages:
        key = (ep_num, page_num)
        if key in all_hashes:
            done += 1
            continue
        dest = ep_dir / filename
        ok = download_jpeg(token, dest)
        if ok:
            try:
                img = Image.open(dest)
                h = imagehash.phash(img)
                all_hashes[key] = (h, str(dest), token, filename)
                done += 1
            except Exception as e:
                failed += 1
        else:
            failed += 1
        if (done + failed) % 50 == 0:
            print(f"  进度: {done+failed}/{total} (失败{failed})", flush=True)
            # 定期保存缓存
            with open(hash_cache_file, "wb") as f:
                pickle.dump(all_hashes, f)

with open(hash_cache_file, "wb") as f:
    pickle.dump(all_hashes, f)
print(f"  完成: 成功{done}, 失败{failed}")

# ── Phase 3: 感知哈希聚类，找高频页面 ──────────────────────────────
print("\nPhase 3: 聚类分析，查找频率>=3的页面...")
HASH_THRESHOLD = 8  # 哈希距离<=8视为同一类内容

items = list(all_hashes.items())  # [(ep_num, page_num), (hash, path, token, filename)]
n = len(items)

# 简单的贪心聚类
visited = [False] * n
clusters = []

for i in range(n):
    if visited[i]:
        continue
    cluster = [i]
    visited[i] = True
    h_i = items[i][1][0]
    for j in range(i+1, n):
        if visited[j]:
            continue
        h_j = items[j][1][0]
        ep_i = items[i][0][0]
        ep_j = items[j][0][0]
        if ep_i != ep_j and (h_i - h_j) <= HASH_THRESHOLD:
            cluster.append(j)
            visited[j] = True
    clusters.append(cluster)

# 筛选出现在 3+ 个不同期的聚类
high_freq = []
for cluster in clusters:
    eps_in_cluster = set(items[idx][0][0] for idx in cluster)
    if len(eps_in_cluster) >= 3:
        # 选最新期的作为代表
        best_idx = max(cluster, key=lambda idx: items[idx][0][0])
        best_key = items[best_idx][0]
        best_val = items[best_idx][1]
        all_sources = sorted([(items[idx][0][0], items[idx][0][1], items[idx][1][1], items[idx][1][2])
                               for idx in cluster], key=lambda x: x[0])
        high_freq.append({
            "freq": len(eps_in_cluster),
            "episodes": eps_in_cluster,
            "best_ep": best_key[0],
            "best_page": best_key[1],
            "best_path": best_val[1],
            "best_token": best_val[2],
            "best_filename": best_val[3],
            "all_sources": all_sources,
        })

high_freq.sort(key=lambda x: -x["freq"])

print(f"\n找到 {len(high_freq)} 组高频页面（频率>=3）：")
for item in high_freq[:20]:
    ep_list = sorted(item["episodes"])
    print(f"\n  频率={item['freq']} 代表：第{item['best_ep']}期第{item['best_page']}页")
    print(f"  出现于：{ep_list}")

# 保存结果
result_path = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/hash_analysis.pkl")
with open(result_path, "wb") as f:
    pickle.dump(high_freq, f)
print(f"\n结果已保存到 hash_analysis.pkl")
