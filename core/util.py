import io
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from functools import wraps
from pathlib import Path

from PIL import Image
from jinja2 import Template

from core.configs import templates_dir
from core.jinja2renders import vh, vw, auto_logo
from core.logger import logger

if platform.system() == 'Windows':
    EXIFTOOL_PATH = Path('./exiftool/exiftool.exe')
    ENCODING = 'gbk'
elif shutil.which('exiftool') is not None:
    EXIFTOOL_PATH = shutil.which('exiftool')
    ENCODING = 'utf-8'
else:
    EXIFTOOL_PATH = Path('./exiftool/exiftool')
    ENCODING = 'utf-8'


def clean_exif_value(value) -> str:
    """清掉控制字符（部分机型在字段末尾写入 \\x00），保留中文等可打印字符"""
    text = '' if value is None else str(value)
    text = ''.join(c for c in text if ord(c) >= 32 or c == '\t')
    return text.strip()


def _get_exif_raw(path) -> dict:
    """调用 exiftool 读取 exif；失败时重试一次（偶发的 perl/杀软占用会导致非零退出码）"""
    exif_dict = {}
    last_error = None
    for attempt in range(2):
        try:
            # stdin 显式置空：打包成 exe 后没有控制台句柄，exiftool 会以退出码 5 静默失败
            result = subprocess.run([str(EXIFTOOL_PATH), '-d', '%Y-%m-%d %H:%M:%S%3f%z', str(path)],
                                    capture_output=True, stdin=subprocess.DEVNULL)
            if result.returncode != 0:
                # exiftool 把错误信息写在 stdout 上，这里两路都带上，方便排查
                detail = (result.stdout or b'')[:200].decode('utf-8', errors='ignore').strip()
                if not detail:
                    detail = (result.stderr or b'')[:200].decode('utf-8', errors='ignore').strip()
                raise RuntimeError(f'exiftool 退出码 {result.returncode}: {detail}')
            output = result.stdout.decode('utf-8', errors='ignore')

            lines = output.splitlines()
            utf8_lines = [line for line in lines]

            for line in utf8_lines:
                # 将每一行按冒号分隔成键值对
                kv_pair = line.split(':')
                if len(kv_pair) < 2:
                    continue
                key = kv_pair[0].strip()
                value = ':'.join(kv_pair[1:]).strip()
                # 将键中的空格移除
                key = re.sub(r'\s+', '', key)
                key = re.sub(r'/', '', key)
                # 将键值对添加到字典中
                exif_dict[key] = value
            for key, value in list(exif_dict.items()):
                # 过滤控制字符（\x00 等）会破坏模板渲染出的 JSON
                exif_dict[key] = clean_exif_value(value)
            return exif_dict
        except Exception as e:
            last_error = e
            exif_dict = {}

    logger.error(f'get_exif error: {path} : {last_error}')
    return exif_dict


# 按 (路径, 修改时间, 大小) 缓存 exiftool 结果，预览时避免重复调用；失败结果不缓存
_exif_cache: dict = {}
_exif_cache_lock = threading.Lock()
_EXIF_CACHE_MAX = 128


def _get_exif_fallback(path) -> dict:
    """
    exiftool 不可用时的兜底方案：用 Pillow 读取常用标签，
    键名与 exiftool 输出保持一致，模板无需改动。
    """
    try:
        from PIL import Image, ExifTags
        with Image.open(path) as img:
            # 尺寸先兜住：即使没有 EXIF（或只有残缺 EXIF），模板定位也不能塌
            size_fields = {}
            if img.width and img.height:
                size_fields = {'ImageWidth': str(img.width), 'ImageHeight': str(img.height)}

            exif = img.getexif()
            if not exif:
                return size_fields
            exif_ifd = exif.get_ifd(ExifTags.IFD.Exif) if hasattr(ExifTags, 'IFD') else {}

            def pick(*tags):
                for tag in tags:
                    value = exif.get(tag)
                    if value is None:
                        value = exif_ifd.get(tag)
                    if value not in (None, ''):
                        return value
                return None

            def ratio(value):
                try:
                    return float(value)
                except (TypeError, ValueError):
                    if isinstance(value, tuple) and len(value) == 2 and value[1]:
                        return value[0] / value[1]
                return None

            def fmt_number(value, digits=1):
                num = ratio(value)
                if num is None:
                    return None
                text = f'{num:.{digits}f}'.rstrip('0').rstrip('.')
                return text

            result = {}
            # 尺寸必须给：模板里的 vw()/vh() 和官方白边都靠它算比例
            result.update(size_fields)
            make = pick(271)
            model = pick(272)
            lens = pick(42036)
            datetime_original = pick(36867, 306)
            f_number = fmt_number(pick(33437, 37378))
            exposure = ratio(pick(33434))
            iso = pick(34855, 34867)
            focal = fmt_number(pick(37386))
            focal35 = fmt_number(pick(41989))

            if make:
                result['Make'] = clean_exif_value(make)
            if model:
                result['CameraModelName'] = clean_exif_value(model)
            if lens:
                result['LensModel'] = clean_exif_value(lens)
            if f_number:
                result['FNumber'] = f_number
            if exposure:
                result['ExposureTime'] = f'1/{round(1 / exposure)}' if exposure < 1 else f'{exposure:g}'
                result['ShutterSpeed'] = result['ExposureTime']
            if iso:
                result['ISO'] = clean_exif_value(iso)
            if focal:
                result['FocalLength'] = f'{focal} mm'
            if focal35:
                result['FocalLengthIn35mmFormat'] = f'{focal35} mm'
            if datetime_original:
                text = clean_exif_value(datetime_original)
                if re.fullmatch(r'\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}', text):
                    text = text.replace(':', '-', 2)
                result['DateTimeOriginal'] = text
            return result
    except Exception as e:
        logger.debug(f'get_exif fallback error: {path} : {e}')
        return {}


def get_exif(path) -> dict:
    """
    获取exif信息（带缓存）
    :param path: 照片路径
    :return: exif信息
    """
    try:
        stat = os.stat(path)
    except OSError as e:
        logger.error(f'get_exif error: {path} : {e}')
        return {}

    key = (os.path.abspath(path), stat.st_mtime_ns, stat.st_size)
    with _exif_cache_lock:
        cached = _exif_cache.get(key)
    if cached is not None:
        return dict(cached)

    exif = _get_exif_raw(key[0])
    if not exif:
        # exiftool 异常时兜底：至少保证基础参数可用
        exif = _get_exif_fallback(key[0])
        if exif:
            logger.warning(f'exiftool 读取失败，已使用 Pillow 兜底: {path}')
        return exif

    with _exif_cache_lock:
        if len(_exif_cache) >= _EXIF_CACHE_MAX:
            _exif_cache.clear()
        _exif_cache[key] = exif
    return dict(exif)


def list_files(path: str, suffixes: set[str], depth: int = 0, max_depth: int = 20):
    """
    使用 pathlib 实现的版本

    Args:
        path: 要扫描的路径
        suffixes: 支持的文件后缀
        depth: 当前递归深度（内部使用）
        max_depth: 最大递归深度，防止无限递归
    """
    result = []
    root = Path(path).resolve()

    if not root.exists():
        return result

    # 防止递归过深
    if depth > max_depth:
        logger.warning(f"list_files: 达到最大递归深度 {max_depth}，跳过 {path}")
        return result

    try:
        # 分离文件夹和文件，分别排序
        items = list(root.iterdir())
        dirs = sorted([i for i in items if i.is_dir()], key=lambda x: x.name.lower(), reverse=True)
        files = sorted([i for i in items if i.is_file()], key=lambda x: (x.stat().st_mtime, x.name.lower()),
                       reverse=True)

        # 先处理文件夹
        for item in dirs:
            if item.name.startswith('.'):
                continue
            # 跳过符号链接，避免无限递归
            if item.is_symlink():
                continue
            children = list_files(str(item), suffixes, depth + 1, max_depth)
            if children:
                result.append({
                    'label': item.name,
                    'value': str(item),
                    'children': children,
                })

        # 再处理文件
        for item in files:
            if item.name.startswith('.'):
                continue
            if item.suffix.lower() in suffixes:
                result.append({
                    'label': item.name,
                    'value': str(item),
                    'is_file': True
                })

    except PermissionError:
        logger.debug(f"list_files: 权限不足，跳过 {path}")
    except Exception as e:
        logger.error(f"list_files: 扫描失败 {path}: {e}")

    return result


def log_rt(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()  # 记录开始时间
        result = func(*args, **kwargs)  # 调用被装饰的函数
        end_time = time.time()  # 记录结束时间
        elapsed_time = (end_time - start_time) * 1000  # 计算运行时间

        logger.debug(f"[monitor]api#{func.__name__} cost {elapsed_time:.2f}ms")
        return result

    return wrapper


def convert_heic_to_jpeg(path: str, quality: int = 90) -> io.BytesIO:
    """转换 HEIC 为 JPEG 字节流"""
    with Image.open(path) as img:
        if img.mode in ('RGBA', 'P', 'LA'):
            img = img.convert('RGB')

        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', quality=quality)
        buffer.seek(0)
        return buffer


# ==================== 模板管理相关方法 ====================

def get_template_path(template_name: str) -> Path:
    """
    获取模板文件的完整路径

    Args:
        template_name: 模板名称（不含扩展名），如 "standard1"

    Returns:
        模板文件的完整 Path 对象
    """
    return templates_dir / f"{template_name}.json"


def get_template(template_name: str) -> Template:
    """
    读取并解析模板文件为 Jinja2 Template 对象

    Args:
        template_name: 模板名称（不含扩展名），如 "standard1"

    Returns:
        Jinja2 Template 对象，已注册 vh, vw, auto_logo 全局函数
    """
    template_path = get_template_path(template_name)
    with open(template_path, encoding='utf-8') as f:
        template_str = f.read()
    template = Template(template_str)
    template.globals['vh'] = vh
    template.globals['vw'] = vw
    template.globals['auto_logo'] = auto_logo
    return template


def get_template_content(template_name: str) -> str:
    """
    获取模板文件的内容（原始字符串）

    Args:
        template_name: 模板名称（不含扩展名），如 "standard1"

    Returns:
        模板文件的原始内容字符串
    """
    template_path = get_template_path(template_name)
    with open(template_path, encoding='utf-8') as f:
        return f.read()


def save_template(template_name: str, content: str) -> None:
    """
    保存模板文件

    Args:
        template_name: 模板名称（不含扩展名），如 "standard1"
        content: 模板内容（JSON 字符串）
    """
    template_path = get_template_path(template_name)
    # 确保目录存在
    template_path.parent.mkdir(parents=True, exist_ok=True)
    with open(template_path, 'w', encoding='utf-8') as f:
        f.write(content)


def create_template(template_name: str, content: str = '[]') -> None:
    """
    创建新的模板文件

    Args:
        template_name: 模板名称（不含扩展名），如 "my_template"
        content: 模板内容（JSON 字符串），默认为空数组 '[]'

    Raises:
        FileExistsError: 如果模板文件已存在
    """
    template_path = get_template_path(template_name)
    if template_path.exists():
        raise FileExistsError(f"模板 '{template_name}' 已存在")
    save_template(template_name, content)


def list_templates() -> list[str]:
    """
    列出所有可用的模板名称

    Returns:
        模板名称列表（不含扩展名）
    """
    if not templates_dir.exists():
        return []
    return [f.stem for f in templates_dir.glob('*.json')]
