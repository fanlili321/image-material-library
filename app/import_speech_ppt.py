"""
对外演讲PPT高频页导入素材库
流程：遍历39个演讲文件夹 → 下载PDF → PyMuPDF转JPEG → phash聚类(≥3) → 导入
"""
import subprocess, json, os, pickle, time, sys, requests, logging, uuid, shutil
from pathlib import Path
from collections import defaultdict
import imagehash
from PIL import Image
import fitz  # pymupdf

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(message)s',
    handlers=[
        logging.FileHandler('/tmp/speech_import.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ]
)
log = logging.getLogger()

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
WORKDIR = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/speech_jpegs")
WORKDIR.mkdir(exist_ok=True)
FLASK_URL = "http://127.0.0.1:5001"

# 39个演讲文件夹
EVENTS = [
    ("20260714", "AVnbfrMa1lKwCrdxicXcGv17n9e", "如何站在客户视角，做好买方财富管理"),
    ("20260705", "KVtYftlQDlLHeYdmObGc9SKOnPf", "大众场线下活动（成都）"),
    ("20260704", "UaAifxiHRl879LdVvwAc3Umznqc", "高净值线下活动（成都）"),
    ("20260628", "GgwIfF1M4lwBPddwlNsceku2nlb", "高净值线下活动（广州、深圳）"),
    ("20260628b","DPAvfIoY0lAg2ldC1micAjg4n0f", "大众场线下活动（广州、深圳）"),
    ("20260611", "HumLfy20BlhmnNd2lhccfE4cnTe", "吴晓波频道直播"),
    ("20260530", "Bm6mf0iJplAiISdIQHVcNmYenNf", "大众场线下活动出版社（杭州）"),
    ("20260530b","IrwnfBrgFlczQfdfb0Pcy5BJnEn", "高净值线下活动（杭州）"),
    ("20260520", "WxOQf0zROlDprVdC9zzcShfJnyf", "吴晓波频道直播"),
    ("20260515", "AZMFfujV1lxVpkdU3yHcuBAXndb", "理财师培训"),
    ("20260411", "KJhqf2Q25lbGQ6d7iUecuBT4nne", "高净值线下活动（北京）"),
    ("20260321", "W5TEfZT2Blk5gSdYsHvc2ZEvnbh", "高净值线下活动（北京）"),
    ("20260426", "Jim4fWLlylXDWFdTFksccBJFnFf", "高净值线下活动（上海）"),
    ("20260426b","PTVUfnxD8ldS2Lde3goc2tkKn53", "出版社线下活动（上海）"),
    ("20260419", "WrYKfyyhPl9bZYdbeZWcxry9nve", "出版社线下活动（北京）"),
    ("20260424", "JdPLf9CsTlxgf7d4kEDcGdO3n1I", "财联社活动"),
    ("20260415", "TQamfhNnHlLAizdu9N4cOrzknOf", "吴晓波频道直播"),
    ("20260106", "BohbfEyrZl197rdZoXPcliMLnOf", "普通投资者资产配置策略详解（吴晓波频道）"),
    ("20251222", "ApJmfTEkvlpUTxdnJhWc5S2mnkb", "一节课搞懂债券基金（吴晓波频道）"),
    ("20250606", "HWS2fBdrmlDQUKdntOFc2ik9nLd", "互联网财富管理解决方案"),
    ("20250225", "IISsfD4oyltRTxdStx7cnR1xnWz", "股市长线法宝第6版（吴晓波频道）"),
    ("20241205", "TdyKfKu4dlr93SdEDajcpllpnbc", "股市长线法宝第6版（出版社直播）"),
    ("20241204", "A6NOfiMITl83AidyLquchx6unOc", "如何做好基金投顾顾问角色（上财）"),
    ("20240123", "KptgfUpNalTDfedY0u6caT4KnBc", "新华财经颁奖经验分享"),
    ("20240115", "KbQZfJYVClU5o6d4UPoc7sL7n9g", "如何做好基金投顾顾问角色（雪球）"),
    ("20231129", "R6RUf8bLNl0fsDdRIJ6c6YjJnth", "如何做好基金投顾顾问角色（上财）"),
    ("20231124", "XsRHfPUAiltlo0dBlr3c3LUgnZg", "钉系列投顾组合和服务方式PPT更新"),
    ("20230513", "WvWrftU2bl1hbgd3xhDcEMqjnid", "钉系列投顾组合和服务方式介绍"),
    ("20221102", "I6SNfiBmUl18Igd9IzJcfZChnKh", "耐心的资本（北大投资论坛）"),
    ("20221201", "CW4ffaSkwlpTildAdaacs8FBncb", "如何做好基金投顾顾问角色（财经大学）"),
    ("20221201b","Qid0faQ9NlAmNmdDMk1cAJfQngf", "如何做好客户陪伴（银行分享）"),
    ("20221216", "BysvfuikNlA2CLd5VzdcjERsnxd", "主动指数跑赢多少"),
    ("20230221", "J8yEfYE5NlddztdCz7pcFIoanee", "如何做好投顾客户陪伴（机构演讲）"),
    ("20230317", "Jo7yfvAKGlsN8GdThFCc8W2Hnt4", "如何做好投顾客户陪伴（金牛奖）"),
    ("20230320", "PbUqfYwsYlC6eXd89Sicqbq6nJe", "如何用基金做好家庭资产配置（杭州）"),
    ("20230406", "IGDFfLMYklrlLLd66Hccey61nUf", "如何做好投顾客户陪伴（机构演讲）"),
    ("20230406b","TTTzfVdG4l32C3dxPGnccW68nWh", "雪球上海活动"),
    ("20230511", "Id9LfvIvIlp6fud5dNscbtvQnic", "基金投顾在国内的发展"),
    ("20230614", "W6C8fhlp3lBFEhdAgNIcTMObnOd", "如何做好基金投顾买方投顾角色（券商）"),
]

def lark_api(path, params):
    r = subprocess.run(
        ["lark-cli", "api", "GET", path, "--params", json.dumps(params)],
        capture_output=True, text=True, env=LARK_ENV, timeout=30
    )
    try:
        return json.loads(r.stdout)
    except:
        return {}

def get_pdf_token(folder_token):
    """找文件夹里第一个 PDF 的 token 和文件名"""
    d = lark_api("/open-apis/drive/v1/files", {"folder_token": folder_token, "page_size": 20})
    pdfs = [(f["token"], f["name"]) for f in d.get("data", {}).get("files", [])
            if f.get("name", "").endswith(".pdf")]
    return pdfs  # 可能有多个PDF

def download_pdf(file_token, filename, dest_dir):
    dest = dest_dir / filename
    if dest.exists() and dest.stat().st_size > 10000:
        return dest
    r = subprocess.run(
        ["lark-cli", "drive", "+download", "--file-token", file_token, "--output", filename],
        capture_output=True, text=True, cwd=str(dest_dir), env=LARK_ENV, timeout=120
    )
    return dest if dest.exists() and dest.stat().st_size > 10000 else None

def pdf_to_jpegs(pdf_path, out_dir, dpi=150):
    """PDF逐页转JPEG，返回 [(page_num, jpeg_path)]"""
    pages = []
    try:
        doc = fitz.open(str(pdf_path))
        for i, page in enumerate(doc, 1):
            mat = fitz.Matrix(dpi/72, dpi/72)
            pix = page.get_pixmap(matrix=mat)
            jpeg_path = out_dir / f"page_{i:03d}.jpg"
            pix.save(str(jpeg_path))
            pages.append((i, jpeg_path))
        doc.close()
    except Exception as e:
        log.error(f"PDF转图失败 {pdf_path}: {e}")
    return pages

def compute_hash(img_path):
    try:
        return imagehash.phash(Image.open(img_path))
    except:
        return None

# ── 第一步：收集所有演讲页的哈希 ─────────────────────────────────────
HASH_CACHE = WORKDIR / "speech_hashes.pkl"
all_hashes = {}  # (event_id, pdf_name, page_num) → (phash, jpeg_path)

if HASH_CACHE.exists():
    with open(HASH_CACHE, "rb") as f:
        all_hashes = pickle.load(f)
    log.info(f"已有哈希缓存: {len(all_hashes)} 页")

for date_id, folder_token, event_name in EVENTS:
    event_dir = WORKDIR / date_id
    event_dir.mkdir(exist_ok=True)

    # 找PDF
    pdfs = get_pdf_token(folder_token)
    if not pdfs:
        log.warning(f"[{date_id}] {event_name[:30]} — 无PDF跳过")
        continue

    for pdf_token, pdf_name in pdfs:
        # 检查是否已处理过
        existing = [k for k in all_hashes if k[0] == date_id and k[1] == pdf_name]
        if existing:
            log.info(f"[{date_id}] {pdf_name[:30]} 已缓存({len(existing)}页)，跳过")
            continue

        log.info(f"[{date_id}] 下载 {pdf_name[:40]}...")
        pdf_path = download_pdf(pdf_token, pdf_name, event_dir)
        if not pdf_path:
            log.warning(f"  下载失败，跳过")
            continue

        log.info(f"  转图中...")
        pages = pdf_to_jpegs(pdf_path, event_dir)
        log.info(f"  共 {len(pages)} 页，计算哈希...")

        for page_num, jpeg_path in pages:
            h = compute_hash(jpeg_path)
            if h:
                all_hashes[(date_id, pdf_name, page_num)] = (h, str(jpeg_path))

        # 增量保存
        with open(HASH_CACHE, "wb") as f:
            pickle.dump(all_hashes, f)
        log.info(f"  ✅ {len(pages)} 页已哈希并缓存")
        time.sleep(0.5)

log.info(f"\n共 {len(all_hashes)} 页哈希完成")

# ── 第二步：跨演讲聚类（≥3次出现）─────────────────────────────────────
log.info("开始聚类分析...")
items = list(all_hashes.items())
THRESHOLD = 8
MIN_FREQ = 3

visited = set()
clusters = []
for i, (ki, (hi, pi)) in enumerate(items):
    if ki in visited:
        continue
    group = [ki]
    visited.add(ki)
    for kj, (hj, pj) in items[i+1:]:
        if kj in visited:
            continue
        if ki[0] == kj[0] and ki[1] == kj[1]:  # 同一PDF跳过
            continue
        if (hi - hj) <= THRESHOLD:
            group.append(kj)
            visited.add(kj)
    # 统计出现在几个不同演讲/PDF里
    sources = set((k[0], k[1]) for k in group)
    if len(sources) >= MIN_FREQ:
        clusters.append((sources, group))

clusters.sort(key=lambda x: -len(x[0]))
log.info(f"找到 {len(clusters)} 组高频页（≥{MIN_FREQ}次）")

# 保存聚类结果
with open(WORKDIR / "speech_clusters.pkl", "wb") as f:
    pickle.dump(clusters, f)

# ── 第三步：导入素材库 ─────────────────────────────────────────────────
log.info("开始导入素材库...")
imported = 0

for sources_set, group in clusters:
    # 选最新日期的作为代表图
    best_key = None
    for k in sorted(group, key=lambda x: x[0], reverse=True):
        h, path = all_hashes[k]
        if Path(path).exists() and Path(path).stat().st_size > 1000:
            best_key = k
            break
    if not best_key:
        continue

    h, img_path = all_hashes[best_key]
    date_id, pdf_name, page_num = best_key

    # 找演讲名称
    event_name = next((e[2] for e in EVENTS if e[0] == date_id), date_id)
    asset_name = f"{event_name[:20]} 第{page_num}页"

    # 出处：列出所有来源
    source_parts = []
    for src_date, src_pdf in sorted(sources_set):
        src_event = next((e[2] for e in EVENTS if e[0] == src_date), src_date)
        _, _, src_page = next(k for k in group if k[0]==src_date and k[1]==src_pdf)
        source_parts.append(f"{src_date} {src_event[:10]} 第{src_page}页")
    source_str = "、".join(source_parts[:8])  # 最多8个

    try:
        with open(img_path, "rb") as f:
            resp = requests.post(
                f"{FLASK_URL}/api/assets",
                files={"file": (Path(img_path).name, f, "image/jpeg")},
                data={
                    "name": asset_name,
                    "source": source_str,
                    "tags": "对外演讲,常用页面",
                    "description": f"在{len(sources_set)}场演讲中出现（频率≥{MIN_FREQ}）",
                    "version_note": "初始版",
                },
                timeout=30,
            )
        if resp.status_code == 201:
            log.info(f"  ✅ {asset_name} ({len(sources_set)}场)")
            imported += 1
        else:
            log.warning(f"  ❌ {asset_name}: {resp.status_code}")
    except Exception as e:
        log.error(f"  ❌ {asset_name}: {e}")
    time.sleep(0.1)

log.info(f"\n✅ 全部完成！导入 {imported}/{len(clusters)} 组")
