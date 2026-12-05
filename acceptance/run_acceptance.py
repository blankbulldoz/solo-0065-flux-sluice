#!/usr/bin/env python3
"""不依赖当前工作目录的验收启动脚本。

无论从哪个目录调用 ``python3 /path/to/acceptance/run_acceptance.py``，
都会把仓库根（本文件的上一级）加入 ``sys.path``，然后运行
:mod:`acceptance.cli`。被测系统 ``fluxsluice`` 即来自该仓库，
无需安装任何第三方包。
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from acceptance.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
