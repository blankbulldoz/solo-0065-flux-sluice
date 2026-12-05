"""``python3 -m fluxsluice.temporal`` 命令行。

子命令：

- ``check``            运行两类输入的完整验收（等价 ``python3 -m examples.temporal_check``）；
- ``solve <plan.json>`` 求解一个时段计划并打印证书式报告；
- ``verify <cert.json>`` 独立核验一份报告/证书；
- ``examples``          列出内置场景。
"""

import argparse
import json
import sys
from pathlib import Path

from . import SCENARIOS, build_plan, solve_document, verify_document


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="矩渠离散时段送达求解")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="运行密集/稀疏两类验收")
    p_solve = sub.add_parser("solve", help="求解时段计划 JSON")
    p_solve.add_argument("plan")
    p_verify = sub.add_parser("verify", help="核验时段证书 JSON")
    p_verify.add_argument("certificate")
    sub.add_parser("examples", help="列出内置场景")

    args = parser.parse_args(argv)

    if args.command == "check":
        from examples.temporal_check import main as check_main
        return check_main(["all"])

    if args.command == "examples":
        for key, meta in SCENARIOS.items():
            variants = ",".join(meta.get("variants", {})) or "-"
            print(f"{key}\t{meta['title']}\tvariants={variants}")
        return 0

    if args.command == "solve":
        report = solve_document(_load(args.plan))
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=False))
        return 0

    if args.command == "verify":
        result = verify_document(_load(args.certificate))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
