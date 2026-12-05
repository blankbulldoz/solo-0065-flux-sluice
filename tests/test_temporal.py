"""离散时段求解的快速单元测试。

完整两类输入验收在 ``python3 -m examples.temporal_check``；这里锁定关键
口径、演示结论、证书核验与压缩/暴力参照一致性，便于 ``python3 -m unittest`` 运行。
"""

import json
import random
import unittest
from pathlib import Path

from fluxsluice.graph.errors import InputError
from fluxsluice.temporal import (
    build_plan,
    compile_plan,
    solve_plan,
    static_merge_solve,
    verify_document,
)
from fluxsluice.temporal.reference import bruteforce_optimum, dense_grid_value
from examples.temporal_check import gen_dense, gen_tiny

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "examples" / "temporal_cases"


class ScenarioTests(unittest.TestCase):
    def test_staggered_static_merge_is_not_executable(self):
        doc = build_plan("staggered")
        report = solve_plan(compile_plan(doc))
        verify_document(report)
        self.assertEqual(report["delivered"], 4)
        self.assertEqual(report["proof"]["cut_capacity"], 4)
        static = static_merge_solve(doc)
        self.assertEqual(static["value"], 6)
        self.assertEqual(static["flow"],
                         {"feed": 6, "early-exit": 4, "late-exit": 2})
        self.assertEqual(report["flow_schedule"]["early-exit"]["1"], 0)
        last = report["deadline_arrivals"][0]
        self.assertEqual((last["edge"], last["arrival"], last["flow"]),
                         ("late-exit", 3, 4))

    def test_single_storage_cap_changes_answer(self):
        reports = {}
        docs = {}
        for variant, expected in (("tight", 3), ("mid", 5), ("open", 6)):
            docs[variant] = build_plan("storage-switch", variant)
            report = solve_plan(compile_plan(docs[variant]))
            verify_document(report)
            reports[variant] = report
            self.assertEqual(report["delivered"], expected)
        without_storage = lambda d: {k: v for k, v in d.items() if k != "storage"}
        self.assertEqual(without_storage(docs["tight"]), without_storage(docs["open"]))
        interval = reports["open"]["inventory_intervals"][0]
        self.assertEqual(interval, {"node": "w", "start": 1, "end": 4, "amount": 3})

    def test_sparse_gap_and_deadline(self):
        doc = build_plan("sparse-gap-deadline")
        plan = compile_plan(doc)
        self.assertEqual(plan.deadline, 10000)
        self.assertLessEqual(plan.nonzero_shift_count(), 120)
        report = solve_plan(plan)
        verify_document(report)
        self.assertEqual(report["delivered"], 36)
        self.assertTrue(any(i["node"] == "hub" and i["start"] == 100
                             and i["end"] == 9000 and i["amount"] == 15
                             for i in report["inventory_intervals"]))
        last = next(r for r in report["deadline_arrivals"] if r["edge"] == "exit-last")
        self.assertEqual((last["departure"], last["transit"], last["arrival"], last["flow"]),
                         (9000, 1000, 10000, 15))

    def test_fixture_files_solve_and_verify(self):
        for path in sorted(FIXTURE_DIR.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            report = solve_plan(compile_plan(doc))
            result = verify_document(report)
            self.assertTrue(result["valid"], path.name)
            self.assertEqual(result["delivered"], report["delivered"], path.name)

    def test_tampered_certificate_rejected(self):
        report = solve_plan(compile_plan(build_plan("staggered")))
        tampered = json.loads(json.dumps(report))
        tampered["delivered"] = 99
        with self.assertRaises(InputError):
            verify_document(tampered)
        tampered = json.loads(json.dumps(report))
        tampered["proof"]["source_side"].append("t#3")
        with self.assertRaises(InputError):
            verify_document(tampered)

    def test_invalid_plan_rejected(self):
        with self.assertRaises(InputError):
            compile_plan({"name": "bad"})
        bad = build_plan("staggered")
        bad["deadline"] = -1
        with self.assertRaises(InputError):
            compile_plan(bad)


class CrossCheckTests(unittest.TestCase):
    def test_dense_random_matches_full_grid(self):
        rng = random.Random(4242)
        for _ in range(6):
            doc = gen_dense(rng)
            plan = compile_plan(doc)
            report = solve_plan(plan)
            verify_document(report)
            self.assertEqual(report["delivered"], dense_grid_value(plan))

    def test_tiny_matches_bruteforce(self):
        rng = random.Random(777)
        checked = 0
        attempts = 0
        while checked < 6 and attempts < 100:
            attempts += 1
            doc = gen_tiny(rng)
            plan = compile_plan(doc)
            variables = [(e.id, s.time, s.capacity) for e in plan.edges
                         if e.tail != plan.sink for s in e.shifts
                         if e.arrival(s) <= plan.deadline]
            combos = 1
            for _e, _t, cap in variables:
                combos *= cap + 1
            if len(variables) > 6 or combos > 2000:
                continue
            report = solve_plan(plan)
            optimum, _choice = bruteforce_optimum(plan)
            self.assertEqual(optimum, report["delivered"],
                             json.dumps(doc, ensure_ascii=False))
            checked += 1
        self.assertEqual(checked, 6)


if __name__ == "__main__":
    unittest.main()
