import configparser
import sys
from pathlib import Path

try:
    # Python 3.11+ 自带 tomllib；打包（PyInstaller）时也更省事
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib

from core import CONFIG_PATH, PROJECT_INFO

fonts_dir = Path('config/fonts')
logos_dir = Path('./config/logos')
templates_dir = Path('./config/templates')

def load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    # 配置文件里有中文模板名，必须显式指定 utf-8，否则在 GBK 环境下会读取失败
    config.read(CONFIG_PATH, encoding='utf-8')
    return config


def load_project_info():
    """读取项目信息；打包运行时依次从解包目录、exe 所在目录、当前目录查找，找不到就用默认值"""
    candidates = []
    base = getattr(sys, '_MEIPASS', None)
    if base:
        candidates.append(Path(base) / PROJECT_INFO)
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys.executable).resolve().parent / PROJECT_INFO)
    candidates.append(Path(PROJECT_INFO))

    for path in candidates:
        try:
            with open(path, 'rb') as f:  # 注意：tomllib 需要以二进制模式（"rb"）打开文件
                return tomllib.load(f)
        except OSError:
            continue
    return {'project': {'version': 'dev'}}
