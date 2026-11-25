#!/usr/bin/env python3
import json
import re
from pathlib import Path

KEYWORD_TAGS = (
    ('红利', '红利'), ('估值', '估值表'), ('星级', '星级'), ('黄金', '黄金'),
    ('债券', '债券'), ('利率', '利率'), ('定投', '定投'), ('止盈', '止盈'),
    ('调仓', '调仓'), ('组合', '组合'), ('月薪宝', '月薪宝'),
    ('主动基金', '主动基金'), ('主动优选', '主动优选'), ('指数增强', '指数增强'),
    ('策略指数', '策略指数'), ('指数基金', '指数'), ('港股', '港股'),
    ('美股', '美股'), ('行业', '行业占比'), ('风格', '风格'),
    ('成长', '成长'), ('价值', '价值'), ('熊市', '熊市'), ('牛熊', '牛熊信号'),
    ('市场底部', '市场底部'), ('长期持有', '长期持有'), ('收益风险', '收益风险'),
    ('现金流', '现金流'), ('微笑曲线', '微笑曲线'), ('购买', '购买方式'),
)


def clean_title(filename):
    title = Path(filename).stem
    title = re.sub(r'\.(\d{3})$', '', title)
    title = re.sub(r'^page[_-]?\d+$', '', title, flags=re.I)
    return title.strip(' _-.')


def suggest(relative_path, filename, ocr_text=''):
    path = relative_path.replace('\\', '/')
    title = clean_title(filename)
    source = relative_path
    tags = []

    ppt_match = re.search(r'(?:^|/)ep(\d+)/(?:.+/)*.+\.(\d{3})\.[^.]+$', path, re.I)
    private_match = re.search(
        r'(?:^|/)private_jpegs/ep(\d+)/(?:.+/)*.+\.(\d{3})\.[^.]+$', path, re.I
    )
    speech_match = re.search(
        r'(?:^|/)speech_jpegs/([^/]+)/(?:.+/)*(?:page[_-]?|.+\.)(\d+)\.[^.]+$',
        path,
        re.I,
    )
    academy_match = re.search(
        r'(?:^|/)academy_jpegs/(\d{8})/(\d+)/image[_-]?(\d+)\.[^.]+$',
        path,
        re.I,
    )
    version_sheet_match = re.search(
        r'(?:^|/)version_sheet_jpegs/([^/]+)/row_(\d+)/image_(\d+)\.[^.]+$',
        path,
        re.I,
    )
    if version_sheet_match:
        sheet_name, row_no, image_no = version_sheet_match.groups()
        metadata_path = (
            Path(__file__).resolve().parent
            / 'version_sheet_jpegs'
            / sheet_name
            / f'row_{row_no}'
            / 'row.json'
        )
        metadata = {}
        try:
            metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        title = metadata.get('project', '').strip() or f'版本管理表第{row_no}行'
        source = f'版本管理表「{sheet_name}」第{row_no}行第{int(image_no)}张'
        tags.extend(['版本管理表', '图片素材'])
        keywords = metadata.get('keywords', '').strip()
        if keywords:
            tags.extend(tag.strip() for tag in re.split(r'[、,，]', keywords) if tag.strip())
        description = '；'.join(filter(None, [
            metadata.get('date', ''),
            metadata.get('reason', ''),
            metadata.get('source_file', ''),
        ]))
    elif academy_match:
        date_code, topic_id, image_no = academy_match.groups()
        metadata_path = (
            Path(__file__).resolve().parent
            / 'academy_jpegs'
            / date_code
            / topic_id
            / 'topic.json'
        )
        metadata = {}
        try:
            metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        display_date = f'{date_code[:4]}-{date_code[4:6]}-{date_code[6:8]}'
        content = re.sub(r'<[^>]+>', ' ', metadata.get('content', '')).strip()
        first_line = next((line.strip() for line in content.splitlines() if line.strip()), '')
        title = first_line[:60] or f'学院帖子 {display_date}'
        author = metadata.get('author', {}).get('name', '')
        source = f'螺丝钉学院 {display_date} 帖子{topic_id} 第{int(image_no)}张'
        tags.extend(['螺丝钉学院', '知识星球'])
        description = f'作者：{author}；{content[:180]}' if author else content[:180]
    elif private_match:
        episode, page = int(private_match.group(1)), int(private_match.group(2))
        source = f'私募直播第{episode}期第{page}页'
        tags.extend(['私募直播', '高净值'])
    elif ppt_match:
        episode, page = int(ppt_match.group(1)), int(ppt_match.group(2))
        source = f'第{episode}期第{page}页'
        tags.append('直播PPT')
    elif speech_match:
        date_code, page = speech_match.group(1), int(speech_match.group(2))
        display_date = date_code
        if re.fullmatch(r'\d{8}[a-z]?', date_code, re.I):
            digits = date_code[:8]
            display_date = f'{digits[:4]}-{digits[4:6]}-{digits[6:8]}{date_code[8:]}'
        source = f'演讲PPT {display_date} 第{page}页'
        title = title or f'演讲素材 {display_date} 第{page}页'
        tags.extend(['课程', '图片素材'])

    haystack = f'{title} {ocr_text}'
    for keyword, tag in KEYWORD_TAGS:
        if keyword in haystack and tag not in tags:
            tags.append(tag)
    if not title:
        title = Path(filename).stem
    return {
        'name': title,
        'source': source,
        'tags': tags,
        'description': locals().get('description', ''),
    }
