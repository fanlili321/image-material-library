#!/usr/bin/env python3
"""递归同步三个飞书共享素材文件夹，并将 PDF/PPT 页面放入原始候选区。"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import fitz

BASE_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = BASE_DIR / 'imports' / 'feishu-shared-manifest.json'
LARK_CLI = Path(os.environ.get('LARK_CLI') or shutil.which('lark-cli') or Path.home() / '.npm-global/bin/lark-cli')
LARK_ENV = {
    **os.environ,
    'LARK_CLI_NO_PROXY': '1',
    'LARKSUITE_CLI_NO_UPDATE_NOTIFIER': '1',
    'LARKSUITE_CLI_NO_SKILLS_NOTIFIER': '1',
}
ROOTS = (
    {
        'key': 'public',
        'name': '公募直播',
        'token': 'fldcn82dxPE6sznG1xWP2OvcLvc',
        'source_dir': 'ppt_jpegs',
    },
    {
        'key': 'private',
        'name': '私募直播',
        'token': 'fldcnFMmJZrDXZnmo8jVcekNSec',
        'source_dir': 'private_jpegs',
    },
    {
        'key': 'speech',
        'name': '对外演讲',
        'token': 'DU88fYBMblNlNmdah5lcHpl8nAc',
        'source_dir': 'speech_jpegs',
    },
)
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
NON_PPT_MATERIAL_RE = re.compile(
    r'预告|回放|回看|二维码|朋友圈|微信号|公众号|学院|个微|企微|直播间|长图|手机样机|WechatIMG'
)


def run_lark(args, cwd=None, timeout=90):
    last_error = '飞书命令失败'
    for attempt in range(5):
        try:
            result = subprocess.run(
                [str(LARK_CLI), *args], cwd=str(cwd or BASE_DIR), env=LARK_ENV,
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            last_error = f'飞书请求超时：{exc}'
            if attempt == 4:
                break
            time.sleep(2 ** attempt)
            continue
        output = result.stdout or result.stderr or ''
        try:
            payload = json.loads(result.stdout) if result.stdout else {}
        except json.JSONDecodeError:
            payload = {}
        error = payload.get('error', {}) if isinstance(payload, dict) else {}
        retryable = (bool(error.get('retryable')) or error.get('code') == 2200
                     or error.get('subtype') == 'transport')
        if not result.returncode and payload.get('ok') is not False:
            return payload
        last_error = str(error or output or last_error)[-500:]
        if not retryable or attempt == 4:
            break
        time.sleep(2 ** attempt)
    raise RuntimeError(last_error)


def list_folder(folder_token):
    files = []
    page_token = ''
    while True:
        params = {'folder_token': folder_token, 'page_size': 200}
        if page_token:
            params['page_token'] = page_token
        payload = run_lark([
            'drive', 'files', 'list',
            '--params', json.dumps(params, ensure_ascii=False),
            '--format', 'json',
        ])
        data = payload.get('data', {})
        files.extend(data.get('files', []))
        if not data.get('has_more'):
            break
        page_token = data.get('next_page_token') or data.get('page_token') or ''
        if not page_token:
            raise RuntimeError(f'文件夹 {folder_token} 分页缺少 next_page_token')
    return files


def walk_folder(folder_token, prefix=''):
    result = []
    queue = [(folder_token, prefix)]
    visited = set()
    while queue:
        token, path_prefix = queue.pop(0)
        if token in visited:
            continue
        visited.add(token)
        for item in list_folder(token):
            name = item.get('name', '').strip()
            relative = f'{path_prefix}/{name}'.strip('/')
            item = {**item, 'remote_path': relative}
            if item.get('type') == 'folder':
                queue.append((item.get('token', ''), relative))
            else:
                result.append(item)
    return result


def safe_name(name):
    return re.sub(r'[/:\0]', '_', name).strip() or 'untitled'


def update_destination(destination, modified, file_token):
    """Return an immutable, per-file directory for a changed remote file.

    A timestamp alone groups every file changed in the same second.  More
    importantly, a previous failed run can already have that timestamp/name
    pair on disk, and the Feishu CLI deliberately refuses to overwrite it.
    Include the stable remote token so old versions remain untouched while a
    retry has a collision-free target.
    """
    stamp = (
        datetime.fromtimestamp(int(modified)).strftime('%Y%m%d%H%M%S')
        if modified.isdigit()
        else datetime.now().strftime('%Y%m%d%H%M%S')
    )
    token_component = re.sub(r'[^A-Za-z0-9._-]', '_', file_token) or 'unknown'
    return destination / 'updates' / f'{stamp}-{token_component}'


def destination_for(root, top_name):
    if root['key'] in {'public', 'private'}:
        match = re.search(r'第\s*(\d+)\s*期', top_name)
        if not match:
            return BASE_DIR / root['source_dir'] / 'unclassified' / safe_name(top_name)
        return BASE_DIR / root['source_dir'] / f'ep{int(match.group(1))}'
    match = re.search(r'(20\d{6})', top_name)
    if not match:
        return BASE_DIR / root['source_dir'] / 'unclassified' / safe_name(top_name)
    base = match.group(1)
    destination = BASE_DIR / root['source_dir'] / base
    suffix = 'b'
    while destination.exists() and not any(destination.iterdir()):
        destination = BASE_DIR / root['source_dir'] / f'{base}{suffix}'
        suffix = chr(ord(suffix) + 1)
    return destination


def download_file(file_token, filename, destination):
    destination.mkdir(parents=True, exist_ok=True)
    run_lark([
        'drive', '+download',
        '--file-token', file_token,
        '--output', filename,
    ], cwd=destination, timeout=180)
    path = destination / filename
    if not path.is_file():
        raise RuntimeError(f'下载后未找到文件：{path}')
    return path


def render_pdf(pdf_path, destination, title):
    destination.mkdir(parents=True, exist_ok=True)
    document = fitz.open(str(pdf_path))
    created = 0
    for page_no, page in enumerate(document, start=1):
        target = destination / f'{title}.{page_no:03d}.jpeg'
        if target.exists():
            continue
        pixmap = page.get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), alpha=False)
        pixmap.save(str(target))
        text = page.get_text('text').strip()
        if text:
            target.with_suffix('.txt').write_text(text, encoding='utf-8')
        created += 1
    document.close()
    return created


def load_manifest():
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'files': {}}


def save_manifest(manifest):
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )


def main():
    manifest = load_manifest()
    known = manifest.setdefault('files', {})
    summary = {
        'roots_scanned': 0,
        'folders_scanned': 0,
        'remote_files_seen': 0,
        'new_remote_files': 0,
        'changed_remote_files': 0,
        'downloaded_files': 0,
        'rendered_images': 0,
        'direct_images': 0,
        'skipped_existing': 0,
        'errors': [],
        'by_source': {},
    }

    for root in ROOTS:
        source_stats = {'folders': 0, 'new_files': 0, 'changed_files': 0, 'images': 0}
        summary['by_source'][root['name']] = source_stats
        top_items = list_folder(root['token'])
        summary['roots_scanned'] += 1
        top_limit = int(os.environ.get('FEISHU_SYNC_MAX_TOP', '0') or 0)
        only_top = [value.strip() for value in os.environ.get('FEISHU_SYNC_ONLY_TOP', '').split(',') if value.strip()]
        eligible = []
        for top in top_items:
            if top.get('type') != 'folder':
                continue
            if top_limit and len(eligible) >= top_limit:
                break
            top_name = top.get('name', '')
            # The historical library deliberately excludes the Academy.  Apply
            # the same material-name exclusion before recursing so Academy PPT
            # PDFs cannot be rendered back into the public-PPT image tree.
            if NON_PPT_MATERIAL_RE.search(top_name):
                continue
            if only_top and not any(value in top_name for value in only_top):
                continue
            destination = destination_for(root, top_name)
            if destination is None:
                continue
            eligible.append((top, top_name, destination))

        # Folder listing is the dominant cost (thousands of remote files).
        # Fetch independent top-level folders concurrently, then keep all
        # downloads and manifest writes sequential below for data safety.
        fetched = []
        workers = min(max(int(os.environ.get('FEISHU_SYNC_WORKERS', '8') or 8), 1), 12)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(walk_folder, top.get('token', ''), top_name):
                (top, top_name, destination)
                for top, top_name, destination in eligible
            }
            for future in as_completed(futures):
                top, top_name, destination = futures[future]
                try:
                    fetched.append((top_name, destination, future.result()))
                except Exception as exc:
                    summary['errors'].append(f"{root['name']} / {top_name}: {exc}")

        for top_name, destination, files in sorted(fetched, key=lambda value: value[0]):
            source_stats['folders'] += 1
            summary['folders_scanned'] += 1
            try:
                summary['remote_files_seen'] += len(files)
                image_files = [
                    item for item in files
                    if Path(item.get('name', '')).suffix.lower() in IMAGE_EXTS
                    and not NON_PPT_MATERIAL_RE.search(item.get('name', ''))
                ]
                pdf_files = [
                    item for item in files
                    if Path(item.get('name', '')).suffix.lower() == '.pdf'
                ]
                selected = image_files if image_files else pdf_files
                for item in selected:
                    token = item.get('token', '')
                    modified = str(item.get('modified_time', ''))
                    identity = f"{root['key']}:{token}"
                    previous = known.get(identity)
                    is_changed = bool(previous and previous.get('modified_time') != modified)
                    is_new = previous is None
                    filename = safe_name(item.get('name', ''))
                    target_dir = destination
                    if is_changed:
                        target_dir = update_destination(destination, modified, token)
                        summary['changed_remote_files'] += 1
                        source_stats['changed_files'] += 1
                    elif is_new:
                        summary['new_remote_files'] += 1
                        source_stats['new_files'] += 1

                    if not is_new and not is_changed:
                        summary['skipped_existing'] += 1
                        continue
                    if (
                        is_new
                        and destination.exists()
                        and (
                            (image_files and (destination / filename).exists())
                            or (
                                not image_files
                                and any(
                                    path.is_file() and path.suffix.lower() in IMAGE_EXTS
                                    for path in destination.glob('*')
                                )
                            )
                        )
                    ):
                        known[identity] = {
                            'modified_time': modified,
                            'remote_path': item.get('remote_path', ''),
                            'local_path': str((destination / filename).relative_to(BASE_DIR)),
                        }
                        summary['skipped_existing'] += 1
                        continue

                    downloaded = download_file(token, filename, target_dir)
                    summary['downloaded_files'] += 1
                    suffix = downloaded.suffix.lower()
                    created = 0
                    if suffix == '.pdf':
                        title = safe_name(downloaded.stem)
                        created = render_pdf(downloaded, target_dir, title)
                        downloaded.unlink(missing_ok=True)
                        summary['rendered_images'] += created
                    elif suffix in IMAGE_EXTS:
                        created = 1
                        summary['direct_images'] += 1
                    source_stats['images'] += created
                    known[identity] = {
                        'modified_time': modified,
                        'remote_path': item.get('remote_path', ''),
                        'local_path': str(target_dir.relative_to(BASE_DIR)),
                    }
                    save_manifest(manifest)
            except Exception as exc:
                summary['errors'].append(f"{root['name']} / {top_name}: {exc}")

    manifest['last_synced_at'] = datetime.now().isoformat(timespec='seconds')
    save_manifest(manifest)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
