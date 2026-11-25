#!/usr/bin/env python3
"""只读同步螺丝钉学院近期帖子图片到素材库待处理区。"""

import json
import mimetypes
import re
import urllib.request
from datetime import datetime
from pathlib import Path

MCP_URL = 'http://localhost:18061/mcp'
GROUP_ID = '281815125451'
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / 'academy_jpegs'
HEADERS = {
    'Content-Type': 'application/json',
    'Accept': 'application/json, text/event-stream',
}


def rpc(payload, session_id=''):
    headers = dict(HEADERS)
    if session_id:
        headers['Mcp-Session-Id'] = session_id
    request = urllib.request.Request(
        MCP_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers=headers,
        method='POST',
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return (
            json.loads(response.read().decode('utf-8') or '{}'),
            response.headers.get('Mcp-Session-Id', session_id),
        )


def connect():
    response, session_id = rpc({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'initialize',
        'params': {
            'protocolVersion': '2025-03-26',
            'capabilities': {},
            'clientInfo': {'name': 'image-material-library', 'version': '1.0'},
        },
    })
    if 'error' in response or not session_id:
        raise RuntimeError(f'知识星球服务初始化失败：{response}')
    rpc({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, session_id)
    return session_id


def call_tool(session_id, name, arguments):
    response, _ = rpc({
        'jsonrpc': '2.0',
        'id': 2,
        'method': 'tools/call',
        'params': {'name': name, 'arguments': arguments},
    }, session_id)
    if 'error' in response:
        raise RuntimeError(response['error'])
    content = response.get('result', {}).get('content', [])
    text = next((item.get('text', '') for item in content if item.get('type') == 'text'), '')
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {'text': text}


def extension_for(content_type, url):
    extension = mimetypes.guess_extension(content_type.split(';')[0].strip()) or ''
    if extension == '.jpe':
        extension = '.jpg'
    if extension in {'.jpg', '.jpeg', '.png', '.gif', '.webp'}:
        return extension
    match = re.search(r'\.(jpg|jpeg|png|gif|webp)(?:\?|$)', url, re.I)
    return f'.{match.group(1).lower()}' if match else '.jpg'


def download_image(url, target_stem):
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=45) as response:
        data = response.read()
        extension = extension_for(response.headers.get('Content-Type', ''), url)
    target = target_stem.with_suffix(extension)
    if not target.exists():
        target.write_bytes(data)
    return target


def main():
    session_id = connect()
    status = call_tool(session_id, 'check_login_status', {})
    if (
        isinstance(status, dict)
        and (
            status.get('logged_in') is False
            or ('未登录' in status.get('text', ''))
        )
    ):
        raise RuntimeError('知识星球登录已失效，请重新登录')
    payload = call_tool(session_id, 'list_topics', {'group_id': GROUP_ID})
    topics = payload.get('topics', [])
    downloaded = existing = image_count = 0
    topic_count = 0
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for topic in topics:
        images = topic.get('images') or []
        if not images:
            continue
        topic_id = str(topic.get('topic_id', '')).strip()
        if not topic_id:
            continue
        created = topic.get('create_time', '')
        date_code = re.sub(r'\D', '', created)[:8]
        if len(date_code) != 8:
            date_code = datetime.now().strftime('%Y%m%d')
        topic_dir = OUTPUT_DIR / date_code / topic_id
        topic_dir.mkdir(parents=True, exist_ok=True)
        metadata = {
            'group_id': GROUP_ID,
            'group_name': '螺丝钉学院',
            'topic_id': topic_id,
            'content': topic.get('content', ''),
            'author': topic.get('author', {}),
            'create_time': created,
            'like_count': topic.get('like_count', 0),
            'comment_count': topic.get('comment_count', 0),
            'image_urls': images,
            'synced_at': datetime.now().isoformat(timespec='seconds'),
        }
        (topic_dir / 'topic.json').write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        topic_count += 1
        for index, url in enumerate(images, start=1):
            image_count += 1
            stem = topic_dir / f'image_{index:03d}'
            if any(stem.with_suffix(ext).exists() for ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                existing += 1
                continue
            download_image(url, stem)
            downloaded += 1

    print(json.dumps({
        'group': '螺丝钉学院',
        'topics_received': len(topics),
        'topics_with_images': topic_count,
        'images_seen': image_count,
        'downloaded': downloaded,
        'existing': existing,
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
