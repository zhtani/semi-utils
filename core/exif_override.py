"""
手动参数覆盖（EXIF Override）

用途：手动镜头没有电子触点，相机不会记录镜头型号、焦距、光圈等信息，
水印模板中对应位置就会变成 "-" 或者 "----"。

本模块提供：
1. 用户可编辑字段与 exiftool 输出标签之间的映射；
2. 输入值归一化（"50" -> "50mm"、"f/1.4" -> "1.4" ...）；
3. 按文件持久化保存的手动参数（config/exif_overrides.json）；
4. 镜头预设（config/exif_presets.json），用于一次性套用到整批照片；
5. 把覆盖值合并进 exif 字典，模板无需任何改动即可使用。
"""

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.logger import logger

OVERRIDES_PATH = Path('config/exif_overrides.json')
PRESETS_PATH = Path('config/exif_presets.json')

# 字段定义: (字段 key, 中文名, exiftool 标签候选列表，第一个为主标签)
FIELD_DEFS = [
    ('camera', '相机型号', ['CameraModelName']),
    ('lens', '镜头型号', ['LensModel', 'Lens']),
    ('focal', '等效焦距', ['FocalLengthIn35mmFormat']),
    ('focal_actual', '实际焦距', ['FocalLength']),
    ('aperture', '光圈', ['FNumber', 'AperatureValue', 'ApertureValue', 'Aperture']),
    ('shutter', '快门', ['ShutterSpeed', 'ShutterSpeedValue', 'ExposureTime']),
    ('iso', 'ISO', ['ISO']),
    ('datetime', '拍摄时间', ['DateTimeOriginal', 'CreateDate']),
    ('make', '品牌', ['Make']),
]

FIELD_TAGS: Dict[str, List[str]] = {key: tags for key, _, tags in FIELD_DEFS}
FIELD_LABELS: Dict[str, str] = {key: label for key, label, _ in FIELD_DEFS}
FIELD_ORDER: List[str] = [key for key, _, _ in FIELD_DEFS]
# 前端界面上可以填写的字段（实际焦距没有暴露在界面上，不参与"缺失"判断）
UI_FIELD_ORDER: List[str] = [key for key in FIELD_ORDER if key != 'focal_actual']

# 表示"没有数据"的占位值
_EMPTY_VALUES = {'', '-', '--', '---', '----', 'none', 'null', 'unknown', 'n/a', '0 mm', '0mm'}

_lock = threading.Lock()


# ==================== 基础读写 ====================

def _read_json(path: Path, default: Any) -> Any:
    try:
        if not path.exists():
            return default
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f'读取 {path} 失败: {e}')
        return default


def _write_json(path: Path, data: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except Exception as e:
        logger.error(f'写入 {path} 失败: {e}')


def normalize_path(path: str) -> str:
    """统一路径格式，作为存储的 key"""
    return os.path.normcase(os.path.abspath(path)).replace('\\', '/')


# ==================== 值归一化 ====================

def is_empty_value(value: Any) -> bool:
    """判断 exif / 用户输入的值是否等于"没有数据" """
    if value is None:
        return True
    text = str(value).strip()
    if text.lower() in _EMPTY_VALUES:
        return True
    # "---" 这类全横线占位
    if text and set(text) <= {'-', ' '}:
        return True
    return False


def normalize_value(field: str, value: Any) -> str:
    """把用户输入整理成模板期望的样子"""
    if value is None:
        return ''
    text = str(value).strip()
    if is_empty_value(text):
        return ''

    if field in ('focal', 'focal_actual'):
        # 去掉空格，"50" -> "50mm"
        text = text.replace(' ', '')
        text = re.sub(r'(?i)mm$', '', text)
        return f'{text}mm' if text else ''

    if field == 'aperture':
        text = text.replace(' ', '')
        text = re.sub(r'(?i)^f/?', '', text)  # f/1.4 -> 1.4
        return text

    if field == 'shutter':
        text = text.replace(' ', '')
        text = re.sub(r'(?i)s$', '', text)  # 1/250s -> 1/250
        return text

    if field == 'iso':
        text = text.replace(' ', '')
        text = re.sub(r'(?i)^iso', '', text)
        return text

    if field == 'datetime':
        # datetime-local 给的是 2026-11-28T20:18
        text = text.replace('T', ' ').replace('/', '-')
        text = re.sub(r'\s+', ' ', text)
        if re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{2}', text):
            text += ':00'
        elif re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}', text):
            text += ' 00:00:00'
        return text

    return text


def clean_overrides(overrides: Optional[dict]) -> Dict[str, str]:
    """过滤掉空值与未知字段，返回可直接持久化的覆盖字典"""
    if not overrides:
        return {}
    cleaned: Dict[str, str] = {}
    for key, value in overrides.items():
        if key not in FIELD_TAGS:
            continue
        normalized = normalize_value(key, value)
        if normalized:
            cleaned[key] = normalized
    return cleaned


# ==================== 覆盖值持久化 ====================

def get_overrides(path: str) -> Dict[str, str]:
    store = _read_json(OVERRIDES_PATH, {})
    return store.get(normalize_path(path), {}) or {}


def all_overrides() -> Dict[str, Dict[str, str]]:
    return _read_json(OVERRIDES_PATH, {})


def set_overrides(path: str, overrides: Optional[dict]) -> Dict[str, str]:
    """保存单个文件的手动参数；overrides 为空表示清除"""
    return set_overrides_many([path], overrides)


def set_overrides_many(paths: List[str], overrides: Optional[dict]) -> Dict[str, Dict[str, str]]:
    """把同一组手动参数写入多个文件（覆盖已存在的值）"""
    cleaned = clean_overrides(overrides)
    with _lock:
        store = _read_json(OVERRIDES_PATH, {})
        for path in paths:
            key = normalize_path(path)
            if cleaned:
                store[key] = cleaned
            else:
                store.pop(key, None)
        _write_json(OVERRIDES_PATH, store)
    return store


def clear_overrides(paths: List[str], fields: Optional[List[str]] = None) -> Dict[str, Dict[str, str]]:
    """清除手动参数；fields 为空时清除全部字段"""
    with _lock:
        store = _read_json(OVERRIDES_PATH, {})
        for path in paths:
            key = normalize_path(path)
            if not fields:
                store.pop(key, None)
                continue
            current = store.get(key) or {}
            for field in fields:
                current.pop(field, None)
            if current:
                store[key] = current
            else:
                store.pop(key, None)
        _write_json(OVERRIDES_PATH, store)
    return store


# ==================== 合并到 exif ====================

def read_exif_fields(exif: dict) -> Dict[str, str]:
    """从 exiftool 输出中取出可编辑字段的当前值"""
    result: Dict[str, str] = {}
    for key, _, tags in FIELD_DEFS:
        value = ''
        for tag in tags:
            raw = exif.get(tag)
            if not is_empty_value(raw):
                value = str(raw).strip()
                break
        result[key] = value
    return result


def apply_overrides(exif: dict, overrides: Optional[dict]) -> dict:
    """
    把手动参数合并进 exif 字典（覆盖优先）。

    模板里所有参数都从 exif.X 取值，因此这里只需替换对应标签即可，
    不需要修改任何模板。
    """
    merged = dict(exif or {})
    cleaned = clean_overrides(overrides)
    if not cleaned:
        return merged

    for field, value in cleaned.items():
        tags = FIELD_TAGS.get(field)
        if not tags:
            continue
        for tag in tags:
            merged[tag] = value

    # 部分模板会直接使用 DateTimeOriginal / CreateDate，统一补一份，避免漏项
    if 'datetime' in cleaned:
        for tag in ('DateTimeOriginal', 'CreateDate'):
            merged[tag] = cleaned['datetime']

    logger.debug(f'已应用手动参数: {cleaned}')
    return merged


def missing_fields(exif: dict, overrides: Optional[dict] = None) -> List[str]:
    """返回仍然缺少数据的字段（用户没填、exif 也没有）"""
    merged = apply_overrides(exif, overrides)
    fields = read_exif_fields(merged)
    return [key for key in UI_FIELD_ORDER if not fields.get(key)]


# ==================== 镜头预设 ====================

def list_presets() -> List[dict]:
    presets = _read_json(PRESETS_PATH, [])
    return presets if isinstance(presets, list) else []


def save_preset(name: str, overrides: Optional[dict]) -> List[dict]:
    cleaned = clean_overrides(overrides)
    if not name or not cleaned:
        return list_presets()
    with _lock:
        presets = list_presets()
        presets = [p for p in presets if p.get('name') != name]
        presets.append({'name': name, 'overrides': cleaned})
        presets.sort(key=lambda p: p.get('name', ''))
        _write_json(PRESETS_PATH, presets)
    return presets


def delete_preset(name: str) -> List[dict]:
    with _lock:
        presets = [p for p in list_presets() if p.get('name') != name]
        _write_json(PRESETS_PATH, presets)
    return presets
