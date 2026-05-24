"""pytest 配置文件 - FoxGrow 集成测试"""

import sys
from pathlib import Path

# 将 foxgrow 根目录加入 Python 路径
foxgrow_root = Path(__file__).resolve().parent.parent
if str(foxgrow_root) not in sys.path:
    sys.path.insert(0, str(foxgrow_root))

pytest_plugins = ("pytest_asyncio",)
