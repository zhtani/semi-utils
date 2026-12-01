"""
白边（相框）支持

两种落地方式，按模板类型自动选择：

1. 模板里带 `watermark` 处理器（水印画在底部留白里）：
   直接把留白注入该处理器，照片四周留白、参数文字落在底部白条上，
   和 2024 版的 `white_margin` 效果一致。

2. 其他模板（水印压在照片上，如 `watermark_with_timestamp`）：
   在管道末尾追加 `margin` 处理器，给整幅成图套一圈白框。
"""
from typing import List, Optional

WHITE = '#ffffff'


def _to_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _image_size(path: Optional[str]):
    """从文件本身读尺寸，作为 EXIF 缺尺寸时的兜底"""
    if not path:
        return 0, 0
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 0, 0


def compute_padding(exif: dict, ratio: float, path: Optional[str] = None) -> int:
    """按图片短边的百分比计算白边宽度（像素）"""
    width = _to_int((exif or {}).get('ImageWidth'))
    height = _to_int((exif or {}).get('ImageHeight'))
    if width <= 0 or height <= 0:
        width, height = _image_size(path)
    if width <= 0 or height <= 0:
        return 0
    return max(1, round(min(width, height) * ratio / 100.0))


def apply_white_margin(steps: List[dict], exif: dict, enabled: bool = False,
                       ratio: float = 2.5, path: Optional[str] = None) -> List[dict]:
    """按需把白边注入处理管道，返回新的步骤列表"""
    if not steps:
        return steps
    try:
        ratio = float(ratio)
    except (TypeError, ValueError):
        ratio = 2.5
    if not enabled or ratio <= 0:
        return steps

    pad = compute_padding(exif, ratio, path)
    if pad <= 0:
        return steps

    result = [dict(step) if isinstance(step, dict) else step for step in steps]

    # 情况一：底栏式水印，留白交给 watermark 处理器
    for step in result:
        if isinstance(step, dict) and step.get('processor_name') == 'watermark':
            step.setdefault('left_margin', pad)
            step.setdefault('right_margin', pad)
            step.setdefault('top_margin', pad)
            # 底部不设：watermark 默认留出 12% 高度写参数，比左右白边更宽，
            # 正是 2024 版的样子；想让底部同样宽可显式传 bottom_margin。
            step['margin_color'] = WHITE
            # watermark 用 color 填充画布底色，只有纯白才算“白边”
            if str(step.get('color') or '').strip().lower() not in {'#ffffff', '#fff', 'white'}:
                step['color'] = WHITE
            return result

    # 情况二：普通模板，整幅图外扩白框
    result.append({
        'processor_name': 'margin',
        'left_margin': pad,
        'right_margin': pad,
        'top_margin': pad,
        'bottom_margin': pad,
        'margin_color': WHITE,
    })
    return result
