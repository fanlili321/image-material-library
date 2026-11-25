"""
后台长跑脚本：下载JPEG→哈希分析→找高频页→导入素材库
支持断点续传，失败自动重试
"""
import subprocess, json, os, pickle, time, sys, requests, logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import imagehash
from PIL import Image
from collections import defaultdict

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(message)s',
    handlers=[
        logging.FileHandler('/tmp/download_analyze.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ]
)
log = logging.getLogger()

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
JPEGDIR = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/ppt_jpegs")
JPEGDIR.mkdir(exist_ok=True)
HASH_CACHE = JPEGDIR / "hashes.pkl"
FLASK_URL = "http://127.0.0.1:5000"

# 先跑最近50期(408-457)，若完成再跑357-407
EPISODES_BATCH1 = list(range(408, 458))   # 50期
EPISODES_BATCH2 = list(range(357, 408))   # 另外51期

# ── 加载 ep_pages ────────────────────────────────────────────────────
with open(JPEGDIR / "ep_pages.pkl", "rb") as f:
    ep_pages = pickle.load(f)

# ── 加载已有哈希缓存 ─────────────────────────────────────────────────
all_hashes = {}
if HASH_CACHE.exists():
    with open(HASH_CACHE, "rb") as f:
        all_hashes = pickle.load(f)
log.info(f"已有哈希缓存: {len(all_hashes)} 页")

def download_one(ep_num, token, filename, max_retry=3):
    ep_dir = JPEGDIR / f"ep{ep_num}"
    ep_dir.mkdir(exist_ok=True)
    dest = ep_dir / filename
    if dest.exists() and dest.stat().st_size > 10000:
        return dest, True
    for attempt in range(max_retry):
        try:
            r = subprocess.run(
                ["lark-cli", "drive", "+download", "--file-token", token, "--output", filename],
                capture_output=True, text=True, cwd=str(ep_dir), env=LARK_ENV,
                timeout=60
            )
            if dest.exists() and dest.stat().st_size > 10000:
                return dest, True
        except subprocess.TimeoutExpired:
            pass
        if attempt < max_retry - 1:
            time.sleep(2 ** attempt)
    return dest, False

def compute_hash(dest_path):
    try:
        img = Image.open(dest_path)
        return imagehash.phash(img)
    except:
        return None

def save_hashes():
    with open(HASH_CACHE, "wb") as f:
        pickle.dump(all_hashes, f)

# ── 下载 + 哈希 ──────────────────────────────────────────────────────
def process_episodes(ep_list, workers=6):
    tasks = []
    for ep_num in ep_list:
        for token, filename, page_num, *_ in ep_pages.get(ep_num, []):
            if (ep_num, page_num) not in all_hashes:
                tasks.append((ep_num, token, filename, page_num))

    log.info(f"待下载: {len(tasks)} 页 (共 {workers} 线程)")
    done = 0
    fail = 0

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(download_one, ep, tok, fn): (ep, pn)
                for ep, tok, fn, pn in tasks}
        for fut in as_completed(futs):
            ep, pn = futs[fut]
            try:
                dest, ok = fut.result()
                if ok:
                    h = compute_hash(dest)
                    if h:
                        all_hashes[(ep, pn)] = (h, str(dest))
                        done += 1
                    else:
                        fail += 1
                else:
                    fail += 1
            except Exception as e:
                fail += 1

            if (done + fail) % 50 == 0:
                log.info(f"  进度: 成功{done} 失败{fail} / {len(tasks)}")
                save_hashes()

    save_hashes()
    log.info(f"批次完成: 成功{done} 失败{fail}")
    return done

# ── 聚类 ────────────────────────────────────────────────────────────
def cluster_hashes(ep_filter=None, threshold=8, min_freq=3):
    items = [(k, v) for k, v in all_hashes.items()
             if ep_filter is None or k[0] in ep_filter]
    log.info(f"聚类分析: {len(items)} 页 阈值={threshold}")

    visited = set()
    clusters = []
    for i, (ki, (hi, pi)) in enumerate(items):
        if ki in visited: continue
        group = [ki]
        visited.add(ki)
        for kj, (hj, pj) in items[i+1:]:
            if kj in visited: continue
            if ki[0] == kj[0]: continue
            if (hi - hj) <= threshold:
                group.append(kj)
                visited.add(kj)
        eps = set(k[0] for k in group)
        if len(eps) >= min_freq:
            clusters.append((eps, group))

    clusters.sort(key=lambda x: -len(x[0]))
    log.info(f"找到 {len(clusters)} 组 (频率>={min_freq})")
    return clusters

# ── 导入到素材库 ─────────────────────────────────────────────────────
# 期号→期名映射（从ep_pages文件名里提取）
def get_ep_title(ep_num):
    pages = ep_pages.get(ep_num, [])
    if pages:
        fn = pages[0][1]  # filename
        return fn.rsplit(".", 2)[0]  # 去掉 .NNN.jpeg
    return f"第{ep_num}期"

def import_cluster(cluster_group, ep_filter):
    """选最新期代表图导入，source记录所有期次"""
    eps_list = sorted([k[0] for k in cluster_group], reverse=True)
    # 优先选已下载成功的最新期
    best_key = None
    for ep in eps_list:
        candidates = [k for k in cluster_group if k[0] == ep]
        for k in candidates:
            h, path = all_hashes[k]
            if Path(path).exists() and Path(path).stat().st_size > 10000:
                best_key = k
                break
        if best_key: break

    if not best_key:
        return False

    h, img_path = all_hashes[best_key]
    ep_num, page_num = best_key
    ep_title = get_ep_title(ep_num)

    asset_name = f"第{ep_num}期 第{page_num}页"
    source_eps = sorted(set(k[0] for k in cluster_group))
    source_str = "、".join([f"第{e}期" for e in source_eps])

    try:
        with open(img_path, "rb") as f:
            resp = requests.post(
                f"{FLASK_URL}/api/assets",
                files={"file": (Path(img_path).name, f, "image/jpeg")},
                data={
                    "name": asset_name,
                    "source": source_str,
                    "tags": "直播PPT,常用页面",
                    "description": f"在{len(source_eps)}期直播中出现（频率≥3）",
                    "version_note": "初始版",
                },
                timeout=30,
            )
        if resp.status_code == 201:
            log.info(f"  ✅ 导入: {asset_name} ({len(source_eps)}期)")
            return True
        else:
            log.warning(f"  ❌ 导入失败 {asset_name}: {resp.status_code}")
            return False
    except Exception as e:
        log.error(f"  ❌ 导入异常 {asset_name}: {e}")
        return False

# ── 主流程 ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    log.info("=" * 60)
    log.info("开始处理 Batch1: 408-457 期 (50期)")
    log.info("=" * 60)

    t0 = time.time()
    done1 = process_episodes(EPISODES_BATCH1, workers=6)
    log.info(f"Batch1完成，耗时{(time.time()-t0)/60:.1f}分钟，成功{done1}页")

    # 如果Batch1完成得足够多，继续Batch2
    batch1_coverage = len([k for k in all_hashes if k[0] in EPISODES_BATCH1])
    total_batch1 = sum(len(ep_pages.get(e,[])) for e in EPISODES_BATCH1)
    coverage_pct = batch1_coverage / max(total_batch1, 1) * 100
    log.info(f"Batch1覆盖率: {batch1_coverage}/{total_batch1} = {coverage_pct:.0f}%")

    if coverage_pct >= 60:
        log.info("=" * 60)
        log.info("覆盖率>=60%，继续 Batch2: 357-407 期")
        log.info("=" * 60)
        done2 = process_episodes(EPISODES_BATCH2, workers=6)
        log.info(f"Batch2完成，成功{done2}页")
    else:
        log.info(f"覆盖率{coverage_pct:.0f}%较低，仅分析Batch1")

    # 聚类分析
    log.info("\n开始聚类分析...")
    all_eps = list(all_hashes.keys())
    covered_eps = set(k[0] for k in all_eps)
    clusters = cluster_hashes(ep_filter=covered_eps, threshold=8, min_freq=3)

    # 保存聚类结果
    result_file = Path("/Users/fanlili/Desktop/范丽丽./图片素材库/cluster_results.pkl")
    with open(result_file, "wb") as f:
        pickle.dump(clusters, f)
    log.info(f"聚类结果已保存 ({len(clusters)}组)")

    # 导入到素材库
    log.info("\n开始导入素材库...")
    imported = 0
    for eps_set, group in clusters:
        if import_cluster(group, covered_eps):
            imported += 1
        time.sleep(0.1)

    log.info(f"\n全部完成! 导入 {imported}/{len(clusters)} 组")
    log.info(f"总耗时: {(time.time()-t0)/60:.1f} 分钟")
