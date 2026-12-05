#!/usr/bin/env sh
# 矩渠自动验收的便携入口：定位脚本所在目录，用标准库 python3 运行。
set -e
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$SCRIPT_DIR/run_acceptance.py" "$@"
