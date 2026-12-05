"""内置教学与验收场景。

- ``staggered``：一组错峰开通的平行边。静态合并把各发运时刻容量加成一个
  即时容量，给出 6；离散时段求解在截止 3 前只能送达 4，静态计划中的
  ``early-exit@1`` 班次在货物到达中转点之前就已发车，不可执行。
- ``storage-switch``：同一网络只改一个库存上限（中转点 w：0 -> 3），
  结论从 3 变为 6；库存 [1,4) 恒定 3 件跨越两个班次之间的空窗。
- ``sparse-gap-deadline``：截止时刻 10000、全图 9 个非零班次的稀疏计划，
  含长达数千时刻的库存空窗跨越、错峰相向边，以及 ``9000 + 1000 = 10000``
  最后一班恰好到期。
- ``dense-relay``：24 时刻以内的密集多路径中继计划，供台面与密集验收使用。
"""

from ..graph.compile import compile_graph
from ..engine.solve import solve as static_solve

STAGGERED = {
    "format": "fluxsluice-temporal-plan/1",
    "name": "错峰平行廊",
    "source": "s",
    "sink": "t",
    "nodes": ["s", "m", "t"],
    "deadline": 3,
    "supply": 20,
    "storage": {},
    "edges": [
        {"id": "feed", "tail": "s", "head": "m", "transit": 2,
         "schedule": [{"time": 0, "capacity": 6}]},
        {"id": "early-exit", "tail": "m", "head": "t", "transit": 1,
         "schedule": [{"time": 1, "capacity": 4}]},
        {"id": "late-exit", "tail": "m", "head": "t", "transit": 1,
         "schedule": [{"time": 2, "capacity": 4}]},
    ],
}

STORAGE_BASE = {
    "format": "fluxsluice-temporal-plan/1",
    "name": "库存一闸",
    "source": "s",
    "sink": "t",
    "nodes": ["s", "w", "t"],
    "deadline": 6,
    "supply": 10,
    "storage": {"w": None},  # 由 build_storage_variant 覆盖为整数
    "edges": [
        {"id": "feed", "tail": "s", "head": "w", "transit": 1,
         "schedule": [{"time": 0, "capacity": 10}]},
        {"id": "haul", "tail": "w", "head": "t", "transit": 1,
         "schedule": [{"time": 1, "capacity": 3},
                      {"time": 4, "capacity": 3}]},
    ],
}

SPARSE_GAP_DEADLINE = {
    "format": "fluxsluice-temporal-plan/1",
    "name": "万刻空窗与到期末班",
    "source": "s",
    "sink": "t",
    "nodes": ["s", "hub", "x", "t"],
    "deadline": 10000,
    "supply": 40,
    "storage": {"hub": 20, "x": 20},
    "edges": [
        {"id": "feed-a", "tail": "s", "head": "hub", "transit": 100,
         "schedule": [{"time": 0, "capacity": 20}]},
        {"id": "exit-early", "tail": "hub", "head": "t", "transit": 100,
         "schedule": [{"time": 100, "capacity": 5}]},
        {"id": "exit-last", "tail": "hub", "head": "t", "transit": 1000,
         "schedule": [{"time": 9000, "capacity": 15}]},
        {"id": "feed-b", "tail": "s", "head": "x", "transit": 10,
         "schedule": [{"time": 0, "capacity": 8},
                      {"time": 500, "capacity": 8}]},
        {"id": "exit-b", "tail": "x", "head": "t", "transit": 5,
         "schedule": [{"time": 10, "capacity": 8},
                      {"time": 510, "capacity": 8}]},
        {"id": "hub-x", "tail": "hub", "head": "x", "transit": 100,
         "schedule": [{"time": 2000, "capacity": 3}]},
        {"id": "x-hub", "tail": "x", "head": "hub", "transit": 100,
         "schedule": [{"time": 3000, "capacity": 3}]},
    ],
}

DENSE_RELAY = {
    "format": "fluxsluice-temporal-plan/1",
    "name": "密集中继",
    "source": "s",
    "sink": "t",
    "nodes": ["s", "a", "b", "t"],
    "deadline": 5,
    "supply": 12,
    "storage": {"a": 4, "b": 3},
    "edges": [
        {"id": "feed-a", "tail": "s", "head": "a", "transit": 1,
         "schedule": [{"time": 0, "capacity": 6}, {"time": 1, "capacity": 6}]},
        {"id": "feed-b", "tail": "s", "head": "b", "transit": 2,
         "schedule": [{"time": 0, "capacity": 5}]},
        {"id": "relay-ab", "tail": "a", "head": "b", "transit": 1,
         "schedule": [{"time": 1, "capacity": 4}, {"time": 2, "capacity": 4}]},
        {"id": "exit-a", "tail": "a", "head": "t", "transit": 1,
         "schedule": [{"time": 2, "capacity": 3}]},
        {"id": "exit-b", "tail": "b", "head": "t", "transit": 1,
         "schedule": [{"time": 2, "capacity": 5}, {"time": 3, "capacity": 5}]},
    ],
}

SCENARIOS = {
    "staggered": {
        "title": "错峰平行边：静态合并为何不可执行",
        "plan": STAGGERED,
        "story": (
            "feed 0 时刻发车、耗时 2，6 件在时刻 2 才到 m；平行出口 early-exit "
            "在时刻 1 就发车 4 件容量，late-exit 在时刻 2 发车 4 件并于时刻 3 "
            "（截止）到达。静态合并把三条边容量当成同时可用，最大流 6；"
            "离散时段最优仅 4，且静态流给 early-exit 的 4 件在发车时无货可装。"
        ),
    },
    "storage-switch": {
        "title": "一个库存上限改变结论",
        "plan": STORAGE_BASE,
        "default_variant": "open",
        "story": (
            "feed 在时刻 1 把 10 件送到 w；haul 时刻 1 有 3 件同刻直发，"
            "时刻 4 另有 3 件班次，货物需在 w 持有 [1,4) 跨越空窗。"
            "w 库存上限 0 时只能送达 3；改成 3 后第二班装满，送达 6。"
        ),
        "variants": {
            "tight": {"storage": {"w": 0}, "expected": 3},
            "mid": {"storage": {"w": 2}, "expected": 5},
            "open": {"storage": {"w": 3}, "expected": 6},
        },
    },
    "sparse-gap-deadline": {
        "title": "稀疏万刻：跨越空窗与末班到期",
        "plan": SPARSE_GAP_DEADLINE,
        "story": (
            "截止 10000，全图 9 个非零班次。hub 的 15 件主货在时刻 100 到齐后"
            "等待到时刻 9000 上 exit-last（耗时 1000，恰好 10000 到达）；"
            "另有 x 支线两班错峰对齐与 hub/x 相向绕行边。"
        ),
        "expected": 36,
    },
    "dense-relay": {
        "title": "24 时刻内密集中继",
        "plan": DENSE_RELAY,
        "story": "deadline=5 的密集多路径计划，含同刻中转与 a/b 有限库存。",
    },
}


def build_plan(key, variant=None):
    """返回场景计划的规范 JSON 字典（深拷贝，可直接提交 API）。"""
    import copy

    if key not in SCENARIOS:
        raise KeyError(f"未知时段场景：{key}")
    meta = SCENARIOS[key]
    plan = copy.deepcopy(meta["plan"])
    variants = meta.get("variants")
    if variants:
        if variant is None:
            variant = meta.get("default_variant", next(iter(variants)))
        if variant not in variants:
            raise KeyError(f"场景 {key} 没有变体 {variant}")
        plan["storage"] = copy.deepcopy(variants[variant]["storage"])
    elif variant is not None:
        raise KeyError(f"场景 {key} 没有变体 {variant}")
    return plan


def static_merged_document(plan_document, how="sum"):
    """把时段计划折叠成现有静态图：每条原边容量=各发运时刻容量之和（或最大值）。

    这正是「把不同时段能力混为一次」的静态口径；用于对照演示，不参与时段求解。
    """
    if how not in ("sum", "max"):
        raise ValueError("合并方式只支持 sum 或 max")
    edges = []
    for edge in plan_document["edges"]:
        caps = [shift["capacity"] for shift in edge["schedule"]]
        merged = sum(caps) if how == "sum" else max(caps, default=0)
        edges.append({"id": edge["id"], "tail": edge["tail"],
                      "head": edge["head"], "capacity": merged})
    return {"name": plan_document["name"] + "·静态合并",
            "source": plan_document["source"], "sink": plan_document["sink"],
            "nodes": list(plan_document["nodes"]), "edges": edges}


def static_merge_solve(plan_document, how="sum"):
    graph = compile_graph(static_merged_document(plan_document, how))
    solution = static_solve(graph)
    return {"value": solution.value, "flow": dict(solution.flow),
            "source_side": list(solution.source_side),
            "document": graph.document()}
