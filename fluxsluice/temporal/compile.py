"""离散时段计划的校验与规范化。

与 ``fluxsluice.graph.compile`` 同一风格：值域、端点、标识全部检查；
规范化后节点与边按标识排序、班次按发运时刻排序，因此与输入数组顺序无关。
"""

from ..graph.errors import InputError
from ..graph.fields import ID, MAX_CAPACITY, identifier, integer
from .model import (
    MAX_DEADLINE,
    MAX_STORAGE,
    MAX_SUPPLY,
    MAX_TIME,
    MAX_TRANSIT,
    PLAN_FORMAT,
    Shift,
    TemporalPlan,
    TimedEdge,
)

PLAN_KEYS = {"name", "source", "sink", "nodes", "deadline", "supply", "edges"}
OPTIONAL_KEYS = {"format", "storage"}
EDGE_KEYS = {"id", "tail", "head", "transit", "schedule"}
SHIFT_KEYS = {"time", "capacity"}


def _exact_keys(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise InputError(f"{label}需要字段：{sorted(keys)}")


def compile_plan(data):
    if not isinstance(data, dict):
        raise InputError("时段计划须为 JSON 对象")
    unknown = set(data) - PLAN_KEYS - OPTIONAL_KEYS
    missing = PLAN_KEYS - set(data)
    if unknown or missing:
        detail = []
        if missing:
            detail.append(f"缺少字段 {sorted(missing)}")
        if unknown:
            detail.append(f"未知字段 {sorted(unknown)}")
        raise InputError("时段计划字段不合：" + "；".join(detail))
    if "format" in data and data["format"] != PLAN_FORMAT:
        raise InputError(f"时段计划格式须为 {PLAN_FORMAT}")

    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise InputError("计划名须含 1 至 80 个字符")

    raw_nodes = data["nodes"]
    if not isinstance(raw_nodes, list) or not 2 <= len(raw_nodes) <= 48:
        raise InputError("节点数须为 2 至 48")
    nodes = {identifier(item, "节点") for item in raw_nodes}
    if len(nodes) != len(raw_nodes):
        raise InputError("节点标识重复")

    source = identifier(data["source"], "源点")
    sink = identifier(data["sink"], "汇点")
    if source == sink or not {source, sink} <= nodes:
        raise InputError("源点与汇点须不同并存在于节点表中")

    deadline = integer(data["deadline"], 0, MAX_DEADLINE, "截止时刻")
    supply = integer(data["supply"], 0, MAX_SUPPLY, "源点给定供给")

    storage = {}
    if "storage" in data:
        raw_storage = data["storage"]
        if not isinstance(raw_storage, dict):
            raise InputError("库存上限 storage 须为节点到非负整数的对象")
        for node, cap in raw_storage.items():
            if not isinstance(node, str) or not ID.fullmatch(node):
                raise InputError("库存节点标识非法")
            if node not in nodes:
                raise InputError(f"库存节点 {node} 不在节点表中")
            storage[node] = integer(cap, 0, MAX_STORAGE, f"节点 {node} 的库存上限")

    raw_edges = data["edges"]
    if not isinstance(raw_edges, list) or len(raw_edges) > 180:
        raise InputError("原边须为列表，最多 180 条")

    edges = {}
    for raw in raw_edges:
        _exact_keys(raw, EDGE_KEYS, "时段原边")
        edge_id = identifier(raw["id"], "原边标识")
        tail = identifier(raw["tail"], "边起点")
        head = identifier(raw["head"], "边终点")
        if edge_id in edges:
            raise InputError(f"原边 {edge_id} 标识重复")
        if tail == head or not {tail, head} <= nodes:
            raise InputError(f"边 {edge_id} 自环或端点未知")
        transit = integer(raw["transit"], 1, MAX_TRANSIT, f"边 {edge_id} 的通行耗时")

        raw_schedule = raw["schedule"]
        if not isinstance(raw_schedule, list):
            raise InputError(f"边 {edge_id} 的发运计划须为列表")
        shifts = {}
        for raw_shift in raw_schedule:
            _exact_keys(raw_shift, SHIFT_KEYS, f"边 {edge_id} 的发运班次")
            at = integer(raw_shift["time"], 0, MAX_TIME, f"边 {edge_id} 发运时刻")
            if at > deadline:
                raise InputError(
                    f"边 {edge_id} 的发运时刻 {at} 晚于截止时刻 {deadline}，"
                    "截止后发运不在计划口径内"
                )
            cap = integer(raw_shift["capacity"], 0, MAX_CAPACITY,
                          f"边 {edge_id} 时刻 {at} 的容量")
            if at in shifts:
                raise InputError(f"边 {edge_id} 在时刻 {at} 有重复班次")
            shifts[at] = Shift(at, cap)
        edge = TimedEdge(edge_id, tail, head, transit,
                         tuple(shifts[k] for k in sorted(shifts)))
        edges[edge_id] = edge

    return TemporalPlan(
        name=name.strip(),
        source=source,
        sink=sink,
        nodes=tuple(sorted(nodes)),
        deadline=deadline,
        supply=supply,
        storage=storage,
        edges=tuple(edges[k] for k in sorted(edges)),
    )
