"""离散时段求解验收。

两类验收输入：

1. 密集计划：deadline ≤ 24（最多 24 个时刻），节点 ≤ 48、原边 ≤ 180；
2. 稀疏计划：deadline 可达 10000，全图非零发运班次 ≤ 120，
   节点 ≤ 48、原边 ≤ 180；报告合并库存不变区间，并核对跨越空窗与末班到期。

运行：

    python3 -m examples.temporal_check            # 全部验收
    python3 -m examples.temporal_check dump DIR    # 导出内置场景 JSON

每个检查组都用独立路径交叉核对：证书核验器、Edmonds–Karp 压缩/全网格参照、
极小实例暴力枚举，以及静态合并口径对照。
"""

import argparse
import json
import random
import sys
import time
import traceback
from pathlib import Path

from fluxsluice.temporal import (
    SCENARIOS,
    build_plan,
    compile_plan,
    solve_plan,
    static_merge_solve,
    verify_document,
)
from fluxsluice.temporal.reference import (
    bruteforce_optimum,
    dense_grid_value,
    edmonds_karp_value,
)
from fluxsluice.graph.errors import InputError

SEED = 20261205


def _solve_doc(doc):
    plan = compile_plan(doc)
    return plan, solve_plan(plan)


def _assert_verified(report):
    result = verify_document(report)
    assert result["valid"] is True
    assert result["delivered"] == report["delivered"] == report["proof"]["cut_capacity"]
    return result


# ---------------------------------------------------------------- 内置场景

def check_scenarios():
    notes = []

    # 1) 错峰平行边：静态合并 6 vs 时段最优 4，静态计划不可执行。
    staggered = build_plan("staggered")
    plan, report = _solve_doc(staggered)
    _assert_verified(report)
    assert report["delivered"] == 4, report["delivered"]
    static = static_merge_solve(staggered)
    assert static["value"] == 6, static
    assert static["flow"] == {"feed": 6, "early-exit": 4, "late-exit": 2}, static["flow"]
    flows = report["flow_schedule"]
    assert flows["early-exit"]["1"] == 0 and flows["late-exit"]["2"] == 4
    late = [r for r in report["deadline_arrivals"] if r["edge"] == "late-exit"][0]
    assert (late["departure"], late["transit"], late["arrival"], late["flow"]) == (2, 1, 3, 4)
    # 不可执行的时序证据：feed 时刻 0 发车、耗时 2 -> m@2；early-exit 在 m@1 发车。
    feed = next(e for e in staggered["edges"] if e["id"] == "feed")
    early = next(e for e in staggered["edges"] if e["id"] == "early-exit")
    feed_arrival = feed["schedule"][0]["time"] + feed["transit"]
    early_departure = early["schedule"][0]["time"]
    assert feed_arrival == 2 and early_departure == 1 and early_departure < feed_arrival
    notes.append("错峰平行廊：静态合并 6（early-exit=4）不可执行，时段最优 4，末班 late-exit 4 件恰在 T=3 到达")

    # 2) 只改一个库存上限：tight=3 / mid=5 / open=6，除 storage 外文档完全相同。
    docs = {v: build_plan("storage-switch", v) for v in ("tight", "mid", "open")}
    values = {}
    for variant, expected in (("tight", 3), ("mid", 5), ("open", 6)):
        _, rep = _solve_doc(docs[variant])
        _assert_verified(rep)
        values[variant] = rep["delivered"]
        assert rep["delivered"] == expected, (variant, rep["delivered"])
    base_tight = {k: v for k, v in docs["tight"].items() if k != "storage"}
    base_open = {k: v for k, v in docs["open"].items() if k != "storage"}
    assert base_tight == base_open
    assert docs["tight"]["storage"] == {"w": 0} and docs["open"]["storage"] == {"w": 3}
    open_rep = _solve_doc(docs["open"])[1]
    interval = next(i for i in open_rep["inventory_intervals"] if i["node"] == "w")
    assert interval == {"node": "w", "start": 1, "end": 4, "amount": 3}, interval
    gap = next(g for g in open_rep["empty_window_crossings"] if g["node"] == "w")
    assert (gap["start"], gap["end"], gap["empty_moments"], gap["amount"]) == (1, 4, 2, 3)
    notes.append("库存一闸：仅 w 上限 0→2→3，送达 3→5→6；[1,4) 合并区间 3 件跨越空窗")

    # 3) 稀疏万刻场景：36 件最优，长空窗 + 末班到期 + 独立 EK 一致。
    sparse_doc = build_plan("sparse-gap-deadline")
    sparse_plan = compile_plan(sparse_doc)
    assert sparse_plan.nonzero_shift_count() == 9 <= 120
    assert len(sparse_plan.nodes) <= 48 and len(sparse_plan.edges) <= 180
    started = time.perf_counter()
    sparse_rep = solve_plan(sparse_plan)
    sparse_seconds = time.perf_counter() - started
    _assert_verified(sparse_rep)
    assert sparse_rep["delivered"] == SCENARIOS["sparse-gap-deadline"]["expected"] == 36
    ek_value = edmonds_karp_value(sparse_plan)
    assert ek_value == 36, ek_value
    last = [r for r in sparse_rep["deadline_arrivals"] if r["edge"] == "exit-last"]
    assert len(last) == 1 and last[0]["arrival"] == 10000 and last[0]["flow"] == 15
    long_interval = [i for i in sparse_rep["inventory_intervals"]
                     if i["node"] == "hub" and i["end"] - i["start"] >= 5000]
    assert long_interval and long_interval[0]["amount"] == 15, sparse_rep["inventory_intervals"]
    assert sparse_rep["deliveries_by_time"]["10000"] == 15
    notes.append(f"稀疏万刻：最优 36（独立 EK 一致，求解 {sparse_seconds:.3f}s）；"
                 "hub [100,9000) 持 15 件跨空窗，exit-last 9000+1000 恰在 10000 到 15 件")

    # 4) 密集中继场景同时过全网格 EK 参照。
    dense_doc = build_plan("dense-relay")
    dense_plan, dense_rep = _solve_doc(dense_doc)
    _assert_verified(dense_rep)
    assert dense_grid_value(dense_plan) == dense_rep["delivered"] == 12
    assert edmonds_karp_value(dense_plan) == 12
    notes.append("密集中继：deadline=5 最优 12，Dinic 压缩网与全网格 Edmonds-Karp 一致")

    # 5) 证书 JSON 往返后仍可核验；篡改必须被拒绝。
    roundtrip = json.loads(json.dumps(sparse_rep))
    assert verify_document(roundtrip)["valid"]
    tampered = json.loads(json.dumps(sparse_rep))
    tampered["delivered"] = tampered["delivered"] + 1
    try:
        verify_document(tampered)
    except InputError:
        pass
    else:
        raise AssertionError("篡改送达量的证书未被拒绝")
    tampered_flow = json.loads(json.dumps(staggered and report))
    tampered_flow["flow_schedule"]["late-exit"]["2"] = 99
    try:
        verify_document(tampered_flow)
    except InputError:
        pass
    else:
        raise AssertionError("超容量流量未被拒绝")
    tampered_side = json.loads(json.dumps(report))
    tampered_side["proof"]["source_side"] = list(report["proof"]["source_side"]) + ["t#3"]
    try:
        verify_document(tampered_side)
    except InputError:
        pass
    else:
        raise AssertionError("把汇点加入源侧的割未被拒绝")
    notes.append("证书 JSON 往返可核验；篡改值、超容量流、非法源侧割均被 422 级拒绝")

    return "；".join(notes)


# ---------------------------------------------------------------- 随机生成

def _doc(name, nodes, source, sink, deadline, supply, storage, edges):
    return {"format": "fluxsluice-temporal-plan/1", "name": name,
            "source": source, "sink": sink, "nodes": nodes,
            "deadline": deadline, "supply": supply, "storage": storage, "edges": edges}


def gen_dense(rng, scale=False):
    deadline = 24 if scale else rng.randint(1, 24)
    n = 48 if scale else rng.randint(3, 10)
    nodes = [f"n{i}" for i in range(n)]
    source, sink = nodes[0], nodes[-1]
    edge_count = 180 if scale else rng.randint(2, 24)
    edges = []
    for i in range(edge_count):
        tail = rng.choice(nodes)
        head = rng.choice(nodes)
        while head == tail:
            head = rng.choice(nodes)
        transit = rng.randint(1, 6 if scale else 4)
        schedule = []
        if scale:
            for t in range(0, max(0, deadline - transit) + 1):
                schedule.append({"time": t, "capacity": rng.randint(1, 1000)})
        else:
            feasible_times = [t for t in range(deadline + 1) if t + transit <= deadline]
            rng.shuffle(feasible_times)
            for t in feasible_times[:rng.randint(0, min(len(feasible_times), 6))]:
                schedule.append({"time": t, "capacity": rng.randint(1, 8)})
            schedule.sort(key=lambda s: s["time"])
        edges.append({"id": f"e{i:03d}", "tail": tail, "head": head,
                      "transit": transit, "schedule": schedule})
    storage = {}
    if scale:
        for v in nodes[1:-1]:
            storage[v] = rng.choice([0, 5, 20, 100])
    else:
        for v in nodes[1:-1]:
            cap = rng.choice([None, 0, 1, 2, 5, 10])
            if cap is not None:
                storage[v] = cap
    supply = 10**6 if scale else rng.randint(1, 300)
    return _doc("随机密集", nodes, source, sink, deadline, supply, storage, edges)


def gen_sparse(rng, extreme=False):
    deadline = 10000 if extreme or rng.random() < 0.4 else rng.randint(60, 3000)
    n = 48 if extreme else rng.randint(3, 12)
    nodes = [f"v{i}" for i in range(n)]
    source, sink = nodes[0], nodes[-1]
    edge_count = 180 if extreme else rng.randint(2, 28)
    edges = [{"id": f"q{i:03d}", "tail": rng.choice(nodes), "head": rng.choice(nodes),
              "transit": rng.randint(1, 2000), "schedule": []}
             for i in range(edge_count)]
    for edge in edges:
        while edge["head"] == edge["tail"]:
            edge["head"] = rng.choice(nodes)
    shift_total = 120 if extreme else rng.randint(1, 40)
    used_pairs = set()
    created = 0
    attempts = 0
    while created < shift_total and attempts < shift_total * 50:
        attempts += 1
        edge_index = rng.randrange(edge_count)
        edge = edges[edge_index]
        transit = edge["transit"]
        roll = rng.random()
        if roll < 0.75 and transit <= deadline:
            departure = rng.randint(0, deadline - transit)
        elif roll < 0.9 and transit <= deadline:
            departure = deadline - transit  # 制造恰好到期班次
        else:
            departure = rng.randint(0, deadline)
        if (edge_index, departure) in used_pairs:
            continue
        used_pairs.add((edge_index, departure))
        cap = rng.randint(1, 1_000_000 if extreme else 50)
        edge["schedule"].append({"time": departure, "capacity": cap})
        created += 1
    for edge in edges:
        edge["schedule"].sort(key=lambda s: s["time"])
    storage = {}
    for v in nodes[1:-1]:
        cap = rng.choice([None, 0, 1, 5, 20, 100])
        if cap is not None:
            storage[v] = cap
    supply = 10**9 if extreme else rng.randint(1, 500)
    return _doc("随机稀疏", nodes, source, sink, deadline, supply, storage, edges)


def gen_extreme_sparse(rng):
    """T=10000 / 48 节点 / 180 边 / 恰好 120 非零班次。

    前两条边构成确定的「长空窗 + 末班到期」主干（v0->v1@100，
    v1 在 [100,9000) 持货，v1->v2 班次 9000 发车、耗时 1000 恰在 10000 到汇点 v2），
    其余 178 条边与 118 个随机班次作为噪声与可能的旁路。
    """
    deadline = 10000
    nodes = [f"v{i}" for i in range(48)]
    source, sink = "v0", "v2"
    edges = [
        {"id": "bb-feed", "tail": "v0", "head": "v1", "transit": 100,
         "schedule": [{"time": 0, "capacity": 50}]},
        {"id": "bb-last", "tail": "v1", "head": "v2", "transit": 1000,
         "schedule": [{"time": 9000, "capacity": 50}]},
    ]
    for i in range(178):
        tail = rng.choice(nodes[3:])   # 噪声边只在 v3..v47 内，与主干 v0-v1-v2 隔离
        head = rng.choice(nodes[3:])
        while head == tail:
            head = rng.choice(nodes[3:])
        edges.append({"id": f"q{i:03d}", "tail": tail, "head": head,
                      "transit": rng.randint(1, 2000), "schedule": []})
    storage = {v: rng.choice([0, 10, 50, 100, 500]) for v in nodes[1:] if v != sink}
    storage["v1"] = 100
    used_pairs = set()
    created = 0
    attempts = 0
    while created < 118 and attempts < 6000:
        attempts += 1
        edge_index = rng.randrange(2, 180)
        edge = edges[edge_index]
        transit = edge["transit"]
        if rng.random() < 0.7 and transit <= deadline:
            departure = rng.randint(0, deadline - transit)
        else:
            departure = rng.randint(0, deadline)
        if (edge_index, departure) in used_pairs:
            continue
        used_pairs.add((edge_index, departure))
        edge["schedule"].append({"time": departure, "capacity": rng.randint(1, 100_000)})
        created += 1
    assert created == 118
    for edge in edges:
        edge["schedule"].sort(key=lambda s: s["time"])
    return _doc("极端稀疏万刻", nodes, source, sink, deadline, 10**9, storage, edges)


def gen_tiny(rng):
    n = rng.randint(2, 4)
    nodes = ["s", "m1", "m2", "t"][:n]
    source, sink = "s", nodes[-1]
    if source == sink:
        nodes = ["s", "t"]
        sink = "t"
    deadline = rng.randint(1, 5)
    edge_count = rng.randint(1, 4)
    edges = []
    for i in range(edge_count):
        tail = rng.choice(nodes)
        head = rng.choice(nodes)
        while head == tail:
            head = rng.choice(nodes)
        transit = rng.randint(1, 2)
        schedule = []
        for t in range(deadline + 1):
            if rng.random() < 0.45:
                schedule.append({"time": t, "capacity": rng.randint(1, 2)})
        edges.append({"id": f"z{i}", "tail": tail, "head": head,
                      "transit": transit, "schedule": schedule})
    storage = {}
    for v in nodes[1:-1]:
        if rng.random() < 0.6:
            storage[v] = rng.choice([0, 1, 2])
    return _doc("极小枚举", nodes, source, sink, deadline, rng.randint(1, 12), storage, edges)


def _check_interval_merge(plan, report):
    """独立按规格复算合并区间，与报告 inventory_intervals 对照。"""
    expected = []
    by_node = {}
    for seg in report["inventory_segments"]:
        by_node.setdefault(seg["node"], []).append(seg)
    for node, segs in by_node.items():
        segs.sort(key=lambda s: (s["from"], s["to"]))
        for seg in segs:
            if seg["amount"] <= 0:
                continue
            if expected and expected[-1]["node"] == node and expected[-1]["end"] == seg["from"] \
                    and expected[-1]["amount"] == seg["amount"]:
                expected[-1]["end"] = seg["to"]
            else:
                expected.append({"node": node, "start": seg["from"],
                                "end": seg["to"], "amount": seg["amount"]})
    expected.sort(key=lambda i: (i["node"], i["start"], i["end"]))
    assert report["inventory_intervals"] == expected


def check_dense_random():
    rng = random.Random(SEED + 1)
    cases = 0
    for index in range(24):
        doc = gen_dense(rng)
        plan = compile_plan(doc)
        _, report = _solve_doc(doc)
        _assert_verified(report)
        ek_dense = dense_grid_value(plan)
        ek_compressed = edmonds_karp_value(plan)
        assert report["delivered"] == ek_dense == ek_compressed, (
            index, report["delivered"], ek_dense, ek_compressed)
        assert report["profile"] == "dense"
        _check_interval_merge(plan, report)
        cases += 1
    # 极小实例暴力枚举（独立语义预言机）。
    brute_cases = 0
    rng_tiny = random.Random(SEED + 2)
    attempts = 0
    while brute_cases < 12 and attempts < 200:
        attempts += 1
        doc = gen_tiny(rng_tiny)
        plan = compile_plan(doc)
        variables = [(e.id, s.time, s.capacity) for e in plan.edges
                     if e.tail != plan.sink for s in e.shifts
                     if e.arrival(s) <= plan.deadline]
        combos = 1
        for _e, _t, cap in variables:
            combos *= cap + 1
        if len(variables) > 6 or combos > 2000:
            continue
        _, report = _solve_doc(doc)
        _assert_verified(report)
        optimum, _choice = bruteforce_optimum(plan)
        assert optimum == report["delivered"], (
            "brute mismatch", json.dumps(doc, ensure_ascii=False), optimum, report["delivered"])
        brute_cases += 1
    assert brute_cases == 12, brute_cases
    return f"密集随机 {cases} 例 Dinic=全网格EK=压缩EK；极小暴力枚举 {brute_cases} 例全部一致"


def check_sparse_random():
    rng = random.Random(SEED + 3)
    cases = 0
    timings = []
    for index in range(16):
        doc = gen_sparse(rng)
        plan = compile_plan(doc)
        started = time.perf_counter()
        _, report = _solve_doc(doc)
        timings.append(time.perf_counter() - started)
        _assert_verified(report)
        ek = edmonds_karp_value(plan)
        assert report["delivered"] == ek, (index, report["delivered"], ek)
        assert report["profile"] == "sparse"
        assert plan.nonzero_shift_count() <= 120
        _check_interval_merge(plan, report)
        # 报告中的到期班次到达时刻必须恰为 deadline 且流量不超容量。
        for row in report["deadline_arrivals"]:
            assert row["arrival"] == plan.deadline and 0 < row["flow"] <= row["capacity"]
        cases += 1
    # 两个极端稀疏规模：T=10000 / 48 节点 / 180 边 / 恰好 120 非零班次，
    # 其中一个带确定的长空窗+末班到期主干。
    extreme_notes = []
    extreme_docs = [gen_extreme_sparse(random.Random(SEED + 100)),
                    gen_sparse(random.Random(SEED + 101), extreme=True)]
    for k, doc in enumerate(extreme_docs):
        plan = compile_plan(doc)
        assert len(plan.nodes) == 48 and len(plan.edges) == 180
        assert plan.nonzero_shift_count() == 120
        started = time.perf_counter()
        _, report = _solve_doc(doc)
        seconds = time.perf_counter() - started
        _assert_verified(report)
        assert seconds < 20, seconds
        ek = edmonds_karp_value(plan)
        assert report["delivered"] == ek, (k, report["delivered"], ek)
        if k == 0:
            assert report["delivered"] >= 50
            last = [r for r in report["deadline_arrivals"] if r["edge"] == "bb-last"]
            assert last and last[0]["arrival"] == 10000 and last[0]["flow"] == 50
            hub_gap = [i for i in report["inventory_intervals"]
                       if i["node"] == "v1" and i["start"] == 100 and i["end"] == 9000]
            assert hub_gap and hub_gap[0]["amount"] == 50
        extreme_notes.append(f"极端稀疏#{k + 1} 送达={report['delivered']}（EK 一致）"
                             f" 展开节点={report['proof']['expanded_nodes']} 求解={seconds:.3f}s")
    return (f"稀疏随机 {cases} 例 Dinic=独立EK（中位耗时 {sorted(timings)[len(timings)//2]:.3f}s）；"
            + "；".join(extreme_notes))


def check_dense_scale():
    doc = gen_dense(random.Random(SEED + 7), scale=True)
    plan = compile_plan(doc)
    assert len(plan.nodes) == 48 and len(plan.edges) == 180
    assert plan.nonzero_shift_count() > 1000
    started = time.perf_counter()
    _, report = _solve_doc(doc)
    seconds = time.perf_counter() - started
    _assert_verified(report)
    assert seconds < 20, seconds
    return (f"满规模密集（48 节点/180 边/{plan.nonzero_shift_count()} 班次/T=24）"
            f"送达={report['delivered']} 展开节点={report['proof']['expanded_nodes']} "
            f"弧={report['proof']['expanded_arcs']} 求解={seconds:.3f}s，证书核验通过")


def check_http():
    from tempfile import TemporaryDirectory
    from examples.requests import running

    with TemporaryDirectory() as directory, running(directory) as client:
        examples = client.request("/sluice/v1/temporal-examples")
        keys = {item["key"] for item in examples["examples"]}
        assert {"staggered", "storage-switch", "sparse-gap-deadline", "dense-relay"} <= keys
        plan = client.call("temporal-example", {"key": "staggered"})["plan"]
        report = client.call("temporal-solve", plan)
        assert report["delivered"] == 4 and report["proof"]["cut_capacity"] == 4
        checked = client.call("temporal-verify", report)
        assert checked["valid"] is True and checked["delivered"] == 4
        tight = client.call("temporal-example", {"key": "storage-switch", "variant": "tight"})
        assert client.call("temporal-solve", tight["plan"])["delivered"] == 3
        client.call("temporal-solve", {"name": "坏计划"}, 422)
        client.call("temporal-example", {"key": "missing"}, 404)
    return "HTTP 接口 temporal-examples/example/solve/verify 走通，非法计划 422、未知场景 404"


GROUPS = [
    ("scenarios", check_scenarios),
    ("dense-random", check_dense_random),
    ("sparse-random", check_sparse_random),
    ("dense-scale", check_dense_scale),
    ("http", check_http),
]


def dump_fixtures(directory):
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    for key, meta in SCENARIOS.items():
        variants = meta.get("variants")
        if variants:
            for variant in variants:
                doc = build_plan(key, variant)
                target = out / f"{key}-{variant}.json"
                target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            doc = build_plan(key)
            target = out / f"{key}.json"
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return sorted(p.name for p in out.glob("*.json"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="离散时段求解验收")
    parser.add_argument("command", nargs="?", default="all", choices=["all", "dump"])
    parser.add_argument("directory", nargs="?", default=None)
    args = parser.parse_args(argv)

    if args.command == "dump":
        directory = args.directory or "examples/temporal_cases"
        files = dump_fixtures(directory)
        print(json.dumps({"dumped": directory, "files": files}, ensure_ascii=False, indent=2))
        return 0

    failures = 0
    for name, fn in GROUPS:
        started = time.perf_counter()
        try:
            note = fn()
            print(json.dumps({"group": name, "ok": True,
                              "seconds": round(time.perf_counter() - started, 3),
                              "result": note}, ensure_ascii=False), flush=True)
        except Exception as exc:  # noqa: BLE001 - 验收脚本需要汇总所有组
            failures += 1
            print(json.dumps({"group": name, "ok": False, "error": str(exc)},
                             ensure_ascii=False), flush=True)
            traceback.print_exc()
    if failures:
        print(json.dumps({"acceptance": "FAILED", "failed_groups": failures}, ensure_ascii=False))
        return 1
    print(json.dumps({"acceptance": "PASSED", "groups": len(GROUPS)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
