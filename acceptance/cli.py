"""命令行入口：``python3 -m acceptance``。"""

import argparse
import os
import sys
import time
from pathlib import Path

from .cases import CASES
from .runner import FOCUS_GROUPS, GROUP_LABELS, REPO_ROOT, run_all


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m acceptance",
        description="矩渠 Flux Sluice 自动验收：枚举最优值 × 证书判定 × 回放帧互证")
    parser.add_argument("--out", default=None,
                        help="结果与可复算输入目录（默认 "
                             "acceptance-results/run-<时间戳>-<pid>/）")
    parser.add_argument("--case", action="append", default=None, metavar="KEY",
                        help="只运行指定用例 key，可重复或用逗号分隔；"
                             "可用 --list 查看")
    parser.add_argument("--base-url", default=None,
                        help="复用已在运行的矩渠 HTTP 服务（默认自建临时"
                             "回环服务与空图目录，保证干净目录可运行）")
    parser.add_argument("--quiet", action="store_true",
                        help="不打印每条 PASS，只打印失败项与汇总")
    parser.add_argument("--list", action="store_true",
                        help="列出全部验收用例后退出")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        for case in CASES:
            print(f"{case.key:22s} [{','.join(case.tags)}] {case.title}")
        return 0

    keys = []
    for item in args.case or []:
        keys.extend(part.strip() for part in item.split(",") if part.strip())
    keys = keys or None

    if args.out:
        out_dir = Path(args.out).expanduser()
    else:
        run_name = f"run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        out_dir = REPO_ROOT / "acceptance-results" / run_name
    out_dir.mkdir(parents=True, exist_ok=True)

    def echo(line=""):
        print(line, flush=True)

    print(f"矩渠自动验收启动：{len(keys) if keys else len(CASES)} 个用例，"
          f"结果目录 {out_dir}")
    report = run_all(out_dir, keys=keys, base_url=args.base_url,
                     echo=echo, verbose=not args.quiet)

    print("\n" + "=" * 72)
    print("验收汇总")
    print("=" * 72)
    print(f"用例 {report['case_count']} 个；检查 {report['total_checks']} 项："
          f"通过 {report['passed']}，失败 {report['failed']}；"
          f"耗时 {report['duration_seconds']}s")
    for group in list(GROUP_LABELS):
        counts = report["group_counts"].get(group, {"pass": 0, "fail": 0})
        if counts["pass"] or counts["fail"]:
            print(f"  - {GROUP_LABELS[group]:6s} ({group:12s}): "
                  f"{counts['pass']} 通过 / {counts['fail']} 失败")

    if report["ok"]:
        print("\n结论：PASS —— 枚举最优值、证书判定与回放带符号动作重建"
              "三方互相印证，专项覆盖全部成立。")
    else:
        print("\n结论：FAIL —— 差异定位如下（按要求的三类）：")
        for group in FOCUS_GROUPS:
            failures = report["focus_failures"].get(group, [])
            if failures:
                print(f"\n  [{GROUP_LABELS[group]} / {group}] {len(failures)} 项：")
                for item in failures:
                    print(f"    * {item['case']} :: {item['check']}")
                    print(f"        {item['detail'][:400]}")
        other = {g: report["focus_failures"].get(g, [])
                 for g in ("interface", "evidence", "harness")
                 if report["focus_failures"].get(g)}
        if other:
            print("\n  支撑类失败：")
            for group, items in other.items():
                for item in items:
                    print(f"    * [{GROUP_LABELS[group]}] {item['case']} :: "
                          f"{item['check']} — {item['detail'][:300]}")
        print(f"\n完整报告：{out_dir / 'report.md'}")
        print(f"结构化结果：{out_dir / 'report.json'}")

    print(f"可复算输入与逐用例观测：{out_dir / 'cases'}/")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
