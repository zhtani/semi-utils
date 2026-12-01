import json

from jinja2 import pass_context

from core.configs import logos_dir

IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg'}


@pass_context
def vw(context, percent):
    exif = context.get('exif', {})
    return int(int(exif.get('ImageWidth', 0)) * percent / 100)


@pass_context
def vh(context, percent):
    exif = context.get('exif', {})
    return int(int(exif.get('ImageHeight', 0)) * percent / 100)


def load_logo_map() -> dict:
    """
    读取 config/logos/logo_map.json，格式 {"品牌关键字": "文件名"}。
    命中时优先使用指定文件，方便给某个品牌固定一张自选 Logo。
    """
    path = logos_dir / 'logo_map.json'
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k).strip().lower(): str(v).strip() for k, v in data.items() if str(k).strip()}


def _logo_path(name) -> str:
    return str((logos_dir / str(name)).absolute()).replace('\\', '/')


@pass_context
def auto_logo(context, brand: str = None):
    """按相机品牌取 Logo：logo_map.json 显式映射 > 文件名包含品牌名 > default.png"""
    exif = context.get('exif', {})
    brand_key = (brand or exif.get('Make') or '').strip().lower() or 'default'

    # 1) 显式映射优先
    for key, filename in load_logo_map().items():
        if key in brand_key and (logos_dir / filename).is_file():
            return _logo_path(filename)

    # 2) 自动匹配：文件名是品牌名的子串（sony.png 匹配 SONY，sony_alpha.png 不匹配）
    partial = None
    for f in logos_dir.iterdir():
        if f.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        stem = f.stem.lower()
        if stem not in brand_key:
            continue
        if stem == brand_key:
            return _logo_path(f.name)
        partial = partial or _logo_path(f.name)

    if partial:
        return partial

    # 3) 兜底
    default = logos_dir / 'default.png'
    return _logo_path(default.name) if default.is_file() else None
