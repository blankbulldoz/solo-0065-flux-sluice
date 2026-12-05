"""标准库 unittest 入口：``python3 -m unittest acceptance.test_acceptance``。

也兼容 ``python3 -m unittest discover`` 与（若环境装有）pytest。
运行时使用临时结果目录与临时图目录、回环随机端口，不写仓库内产物。
需要保留可复算输入与分类报告时，请直接运行 ``python3 -m acceptance``。
"""

import tempfile
import unittest
from pathlib import Path

from acceptance.runner import run_all


class FluxSluiceAcceptanceTests(unittest.TestCase):
    def test_all_acceptance_cases_pass(self):
        with tempfile.TemporaryDirectory(prefix="juqu-acceptance-") as tmp:
            report = run_all(Path(tmp), echo=None, verbose=False)
        if not report["ok"]:
            lines = ["自动验收存在失败项："]
            for group, failures in report["focus_failures"].items():
                for item in failures:
                    lines.append(
                        f"[{group}] {item['case']} :: {item['check']} — "
                        f"{item['detail']}")
            self.fail("\n".join(lines))

    def test_case_catalog_covers_required_scenarios(self):
        from acceptance.cases import CASES
        keys = {case.key for case in CASES}
        for required in ("two-min-cuts", "alt-flows", "parallel-opposite",
                         "identity-swap", "sample-ladder",
                         "sample-corridor"):
            self.assertIn(required, keys)


if __name__ == "__main__":
    unittest.main()
