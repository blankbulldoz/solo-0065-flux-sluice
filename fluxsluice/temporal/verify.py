"""时段计划证书的独立核验。

核验不相信求解轨迹，只检查证书自身与原图口径：

1. 重新编译内嵌计划并复算内容地址；
2. 逐班次流量为整数且不超过该发运时刻容量，截止后/汇点发出班次流量必须为 0；
3. 在压缩时间展开网络上按弧核对节点-时刻守恒、库存上限与供给上限；
4. 由证书给出的源侧标签集合独立重算割容量，并要求
   报告送达量 == 守恒核算送达量 == 重算割容量。

任一步失败都抛 ``InputError``（HTTP 层映射为 422）。
"""

from ..graph.errors import InputError
from ..graph.fields import integer
from .compile import compile_plan
from .model import CERT_FORMAT, INF_CAP
from .network import K_LABEL, S_LABEL, build_expanded, node_label


def verify_document(document):
    if not isinstance(document, dict):
        raise InputError("时段证书须为 JSON 对象")
    if document.get("format") != CERT_FORMAT:
        raise InputError(f"时段证书格式须为 {CERT_FORMAT}")
    plan_doc = document.get("plan")
    if not isinstance(plan_doc, dict):
        raise InputError("证书缺少完整计划 plan")
    plan = compile_plan(plan_doc)

    if document.get("plan_id") not in (None, plan.plan_id()):
        raise InputError("计划内容与 plan_id 不一致")

    declared = integer(document.get("delivered"), 0, 10**18, "声明送达量")
    schedule = document.get("flow_schedule")
    if not isinstance(schedule, dict):
        raise InputError("证书缺少 flow_schedule")

    # ---- 1) 逐班次容量核对 ----
    flow = {}
    edge_ids = {edge.id for edge in plan.edges}
    if set(schedule) != edge_ids:
        raise InputError("flow_schedule 的原边标识集须与计划完全一致")
    for edge in plan.edges:
        by_time = schedule[edge.id]
        if not isinstance(by_time, dict):
            raise InputError(f"边 {edge.id} 的发运流量须为时刻到整数的对象")
        expected_times = {str(s.time) for s in edge.shifts}
        if set(by_time) != expected_times:
            raise InputError(f"边 {edge.id} 的流量时刻须覆盖全部班次且不多余")
        for shift in edge.shifts:
            x = integer(by_time[str(shift.time)], 0, shift.capacity,
                        f"边 {edge.id} 时刻 {shift.time} 的流量")
            flow[(edge.id, shift.time)] = x
            if edge.arrival(shift) > plan.deadline and x != 0:
                raise InputError(
                    f"边 {edge.id} 时刻 {shift.time} 的班次晚于截止到达，流量必须为 0")
            if edge.tail == plan.sink and x != 0:
                raise InputError(f"汇点发出的边 {edge.id} 不计入送达网络，流量必须为 0")

    # ---- 2) 展开网络上的守恒与边界核对 ----
    network = build_expanded(plan)
    # 按记录类型累计每条展开弧的申报流量。
    arc_flow = {}

    def shift_flow_of(arc):
        d = arc.descriptor
        return flow[(d["edge"], d["departure"])]

    # 库存段申报值（证书应给出；缺失时按 0 处理会在守恒处暴露）。
    segment_amount = {}
    segments = document.get("inventory_segments") or []
    if not isinstance(segments, list):
        raise InputError("inventory_segments 须为列表")
    for seg in segments:
        if not isinstance(seg, dict):
            raise InputError("库存段格式非法")
        key = (seg.get("node"), seg.get("from"), seg.get("to"))
        amount = integer(seg.get("amount"), 0, 10**18, "库存段金额")
        cap = plan.storage_cap(seg["node"]) if seg.get("node") in plan.nodes else None
        if cap is not None and amount > cap:
            raise InputError(f"节点 {seg.get('node')} 库存 {amount} 超过上限 {cap}")
        segment_amount[key] = amount

    # 交付量按汇点到达班次直接核算。
    delivered_by_shifts = 0
    delivery_at = {}
    for arc in network.arcs:
        if arc.kind == "shift":
            x = shift_flow_of(arc)
            arc_flow[id(arc)] = x
            d = arc.descriptor
            if d["head"] == plan.sink:
                delivered_by_shifts += x
                delivery_at[d["arrival"]] = delivery_at.get(d["arrival"], 0) + x
        elif arc.kind == "inventory":
            key = (arc.descriptor["node"], arc.descriptor["from"], arc.descriptor["to"])
            x = segment_amount.get(key)
            if x is None:
                # 证书未列的零库存段允许；正流量段缺失则守恒会失败。
                x = 0
            if x > arc.cap and arc.cap < INF_CAP:
                raise InputError("库存弧流量超过节点库存上限")
            arc_flow[id(arc)] = x
        elif arc.kind == "delivery":
            t = arc.descriptor["time"]
            x = delivery_at.get(t, 0)
            arc_flow[id(arc)] = x
        elif arc.kind == "supply":
            arc_flow[id(arc)] = None  # 由源点守恒反推
        else:  # pragma: no cover
            raise InputError("未知展开弧类型")

    # 节点-时刻守恒：对每个展开节点汇总入/出申报流量。
    incoming = {label: 0 for label in network.labels}
    outgoing = {label: 0 for label in network.labels}
    supply_arc = None
    for arc in network.arcs:
        x = arc_flow[id(arc)]
        if arc.kind == "supply":
            supply_arc = arc
            continue
        if x is None:
            continue
        outgoing[arc.fr_label] += x
        incoming[arc.to_label] += x

    # 超级汇的流入必须等于班次核算送达量。
    k_in = incoming[K_LABEL]
    if k_in != delivered_by_shifts:
        raise InputError("汇点累计与汇点到达班次流量不一致")

    # 源点时刻 0 的供给弧流量由守恒反推（供给弧本身未计入上面的入/出累计），
    # 须落在 [0, plan.supply]；把它补记为 source#0 的入流后再做守恒巡检。
    source_zero = node_label(plan.source, 0)
    supply_used = outgoing[source_zero] - incoming[source_zero]
    if supply_used < 0 or supply_used > plan.supply:
        raise InputError(f"源点给定供给使用量 {supply_used} 超出供给 {plan.supply}")
    if supply_arc is None:  # pragma: no cover - 网络构造必含供给弧
        raise InputError("供给弧缺失")
    incoming[source_zero] += supply_used

    # 其余所有展开节点（除超级源/超级汇）必须守恒。
    for label in network.labels:
        if label in (S_LABEL, K_LABEL):
            continue
        if incoming[label] != outgoing[label]:
            raise InputError(
                f"时间展开节点 {label} 不守恒：入 {incoming[label]} / 出 {outgoing[label]}")

    if delivered_by_shifts != declared:
        raise InputError(
            f"声明送达 {declared} 与逐班次核算 {delivered_by_shifts} 不一致")

    # ---- 3) 源侧割独立重算（最优性上界）----
    proof = document.get("proof") or {}
    side = proof.get("source_side")
    if not isinstance(side, list) or not all(isinstance(x, str) for x in side):
        raise InputError("证书缺少 proof.source_side 标签列表")
    side_set = set(side)
    if S_LABEL not in side_set or K_LABEL in side_set:
        raise InputError("源侧割必须包含超级源且不含超级汇")
    unknown = side_set - set(network.labels)
    if unknown:
        raise InputError(f"源侧含未知时间展开标签：{sorted(unknown)[:5]}")

    cut_capacity = 0
    crossing = []
    for arc in network.arcs:
        if arc.fr_label in side_set and arc.to_label not in side_set:
            cut_capacity += arc.cap
            crossing.append(arc.descriptor)
    reported_cut = proof.get("cut_capacity")
    if reported_cut is not None and integer(reported_cut, 0, 10**18, "割容量") != cut_capacity:
        raise InputError("证书声明割容量与按源侧重算结果不一致")
    if cut_capacity != declared:
        raise InputError(
            f"最优性不成立：送达 {declared} 与源侧割容量 {cut_capacity} 不相等")

    # 合并区间与库存段一致性（若证书提供了合并区间）。
    intervals = document.get("inventory_intervals")
    if isinstance(intervals, list):
        for iv in intervals:
            if not isinstance(iv, dict):
                raise InputError("库存合并区间格式非法")
            amount = integer(iv.get("amount"), 0, 10**18, "区间库存")
            if amount <= 0:
                raise InputError("合并库存区间金额须为正")
            cap = plan.storage_cap(iv["node"]) if iv.get("node") in plan.nodes else None
            if cap is not None and amount > cap:
                raise InputError(f"合并区间节点 {iv.get('node')} 库存超过上限")

    return {
        "valid": True,
        "plan_id": plan.plan_id(),
        "delivered": declared,
        "cut_capacity": cut_capacity,
        "supply_used": supply_used,
        "cut_items": crossing,
    }
