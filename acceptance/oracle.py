"""独立参照：枚举小整数网络的全部整数流与全部源侧割。

这里的任何判断都不调用 ``fluxsluice.engine`` / ``fluxsluice.evidence``，
只消费公开接口返回的图文档（普通 dict），因此它是与实现算法无关的裁判：

1. 对每条边枚举 ``0..capacity`` 的全部整数取值，逐向量检查容量界、
   内部节点守恒与源汇净额，取可行流的最大送达量作为**独立最优值**；
2. 对源侧（必须含源、排除汇）做子集枚举，按“只累计源侧跨向汇侧的
   原边”的方向口径计算割容量，得到**全部最小割**；
3. 两个独立极值（枚举最大流值与枚举最小割容量）必须相等，作为参照
   自身的一致性自检；
4. 顺带给出拓扑特征（平行边组、相向原边对）与证书的独立判定。

网络规模被 :mod:`acceptance.cases` 限制在可全量枚举的小图上。
"""

from collections import defaultdict
from hashlib import sha256
from itertools import product
import json

CERTIFICATE_FORMAT = "fluxsluice-optimum/1"


# ---------------------------------------------------------------------------
# 基础口径（与 PROJECT_SPEC 的计算口径一致，但这里是独立重写）
# ---------------------------------------------------------------------------

def edge_ids(graph):
    return [edge["id"] for edge in graph["edges"]]


def balances(graph, flow):
    """返回每个节点的 (流出-流入) 余额：边 tail 减、head 加。"""
    balance = {node: 0 for node in graph["nodes"]}
    for edge in graph["edges"]:
        value = flow[edge["id"]]
        balance[edge["tail"]] -= value
        balance[edge["head"]] += value
    return balance


def validate_flow(graph, flow):
    """按公开合同独立校验逐边流。

    返回 ``(value, problems)``：``value`` 为汇点净送达量（流非法时仍尽量
    计算），``problems`` 为人类可读的差异列表，空列表表示合法。
    """
    problems = []
    ids = edge_ids(graph)
    if not isinstance(flow, dict):
        return None, ["流不是对象"]
    missing = [eid for eid in ids if eid not in flow]
    extra = [key for key in flow if key not in set(ids)]
    if missing:
        problems.append(f"缺少边流量键: {sorted(missing)}")
    if extra:
        problems.append(f"存在图外边流量键: {sorted(extra)}")
    if missing or extra:
        return None, problems

    for edge in graph["edges"]:
        value = flow[edge["id"]]
        if type(value) is not int or isinstance(value, bool):
            problems.append(f"边 {edge['id']} 的流量不是整数: {value!r}")
        elif value < 0 or value > edge["capacity"]:
            problems.append(
                f"边 {edge['id']} 流量 {value} 超出容量区间 [0, {edge['capacity']}]")
    if problems:
        return None, problems

    balance = balances(graph, flow)
    for node in graph["nodes"]:
        if node not in (graph["source"], graph["sink"]) and balance[node] != 0:
            problems.append(f"内部节点 {node} 不守恒，余额(出-入)={balance[node]}")
    source_balance = balance[graph["source"]]
    sink_balance = balance[graph["sink"]]
    if source_balance != -sink_balance:
        problems.append(
            f"源汇净额不一致: 源余额={source_balance}, 汇余额={sink_balance}")
    value = sink_balance
    if value < 0:
        problems.append(f"汇点净送达量为负: {value}")
    return value, problems


def legal_source_side(graph, side):
    """校验源侧列表合同，返回 ``(ok, reason)``。"""
    if not isinstance(side, list):
        return False, "source_side 须为节点列表"
    if len(set(side)) != len(side):
        return False, "source_side 含重复节点"
    nodes = set(graph["nodes"])
    outside = [node for node in side if node not in nodes]
    if outside:
        return False, f"source_side 含图外节点: {sorted(outside)}"
    if graph["source"] not in side:
        return False, "source_side 必须包含源点"
    if graph["sink"] in side:
        return False, "source_side 必须排除汇点"
    return True, ""


def cut_report(graph, side):
    """按方向口径独立计算一个源侧的割。

    出边：tail 在源侧、head 不在；入边：head 在源侧、tail 不在
    （入边只旁列，不计入容量上界）。
    """
    side_set = set(side)
    outgoing_edges = [e for e in graph["edges"]
                      if e["tail"] in side_set and e["head"] not in side_set]
    incoming_ids = [e["id"] for e in graph["edges"]
                     if e["head"] in side_set and e["tail"] not in side_set]
    return {
        "source_side": sorted(side_set),
        "outgoing": [e["id"] for e in outgoing_edges],
        "incoming": incoming_ids,
        "capacity": sum(e["capacity"] for e in outgoing_edges),
    }


def canonical_graph_id(graph):
    """复算公开内容地址（与 graph.identity 的规范字节口径一致）。"""
    document = json.dumps(graph, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True).encode("utf-8")
    return sha256(document).hexdigest()


# ---------------------------------------------------------------------------
# 全量枚举参照
# ---------------------------------------------------------------------------

def topology_features(graph):
    """提取平行边组与相向原边对，用于专项覆盖的性质门。"""
    groups = defaultdict(list)
    for edge in graph["edges"]:
        groups[(edge["tail"], edge["head"])].append(edge["id"])
    parallel_groups = [sorted(ids) for ids in groups.values() if len(ids) >= 2]
    directed = {(edge["tail"], edge["head"]) for edge in graph["edges"]}
    opposite_pairs = []
    consumed = set()
    for tail, head in sorted(directed):
        if (head, tail) in directed and (tail, head) not in consumed:
            opposite_pairs.append(sorted([tail, head]))
            consumed.add((tail, head))
            consumed.add((head, tail))
    return {"parallel_groups": parallel_groups, "opposite_pairs": opposite_pairs}


def enumerate_reference(graph, max_flows_keep=32):
    """全量枚举流向量与源侧割，建立独立参照。

    返回 dict：
      optimum              枚举得到的最大流值
      min_cut_capacity     枚举得到的最小割容量
      min_cuts             全部最小割源侧（排序后的节点列表）
      max_flow_count       合法最优流向量总数
      max_flows            前若干个最优流（用于构造替代证书）
      vector_count         枚举的流向量总数
      feasible_count      合法流向量数
      non_min_cuts         若干非最小割源侧（伪造割用）
      topology             拓扑特征
      oracle_consistent    两个极值是否相等（参照自检）
    """
    ids = edge_ids(graph)
    capacities = [edge["capacity"] for edge in graph["edges"]]

    optimum = 0
    vector_count = 0
    feasible_count = 0
    max_flow_count = 0
    max_flows = []

    for values in product(*(range(cap + 1) for cap in capacities)):
        vector_count += 1
        flow = dict(zip(ids, values))
        value, problems = validate_flow(graph, flow)
        if problems:
            continue
        feasible_count += 1
        if value > optimum:
            optimum = value
            max_flow_count = 1
            max_flows = [flow]
        elif value == optimum:
            max_flow_count += 1
            if len(max_flows) < max_flows_keep:
                max_flows.append(flow)

    source = graph["source"]
    sink = graph["sink"]
    internal = [node for node in graph["nodes"] if node not in (source, sink)]

    # 先枚举全部源侧并计算割容量，再按全局最小容量分类，避免枚举顺序
    # 导致“非最小割”列表被后来出现的更小割清空。
    all_cuts = []
    for mask in range(1 << len(internal)):
        side = {source}
        for index, node in enumerate(internal):
            if (mask >> index) & 1:
                side.add(node)
        all_cuts.append(cut_report(graph, sorted(side)))

    min_capacity = min(report["capacity"] for report in all_cuts)
    min_cuts = [report["source_side"] for report in all_cuts
                if report["capacity"] == min_capacity]
    non_min_cuts = [report["source_side"] for report in all_cuts
                    if report["capacity"] > min_capacity][:16]

    return {
        "optimum": optimum,
        "min_cut_capacity": min_capacity,
        "min_cuts": min_cuts,
        "non_min_cuts": non_min_cuts,
        "max_flow_count": max_flow_count,
        "max_flows": max_flows,
        "vector_count": vector_count,
        "feasible_count": feasible_count,
        "topology": topology_features(graph),
        "oracle_consistent": optimum == min_capacity,
        "enumeration_note": (
            f"枚举 {vector_count} 个逐边整数向量、{1 << len(internal)} 个源侧子集；"
            f"合法流 {feasible_count} 个，最优流 {max_flow_count} 个，"
            f"最小割 {len(min_cuts)} 个"
        ),
    }


# ---------------------------------------------------------------------------
# 证书独立判定（与实现的 evidence.certificate.verify 完全分开）
# ---------------------------------------------------------------------------

def judge_certificate(graph, certificate, reference):
    """独立判定一张最优性证书是否成立。

    ``graph`` 取证书内嵌的原图（核验器也是先编译证书图再比对地址）。
    返回 ``(verdict, problems)``；``verdict`` 为 True 表示按独立口径
    这是一张合法最优证书。
    """
    problems = []
    if not isinstance(certificate, dict):
        return False, ["证书不是 JSON 对象"]
    if certificate.get("format") != CERTIFICATE_FORMAT:
        problems.append(f"证书格式标识不是 {CERTIFICATE_FORMAT}: "
                        f"{certificate.get('format')!r}")

    cert_graph = certificate.get("graph")
    if not isinstance(cert_graph, dict):
        problems.append("证书缺少内嵌 graph")
        return False, problems

    declared_id = certificate.get("graph_id")
    expected_id = canonical_graph_id(cert_graph)
    if declared_id != expected_id:
        problems.append(
            f"图地址不一致: 证书声明 {declared_id!r}，按内嵌图复算 {expected_id!r}")

    declared_value = certificate.get("value")
    total_capacity = sum(e["capacity"] for e in cert_graph.get("edges", []))
    if type(declared_value) is not int or isinstance(declared_value, bool) \
            or not 0 <= declared_value <= total_capacity:
        problems.append(f"声明输送量不是合法整数: {declared_value!r}")
        declared_value = None

    flow_value, flow_problems = validate_flow(cert_graph, certificate.get("flow"))
    problems.extend("流量: " + item for item in flow_problems)

    side_ok, side_reason = legal_source_side(cert_graph, certificate.get("source_side"))
    if not side_ok:
        problems.append("割源侧非法: " + side_reason)
        cut_capacity = None
    else:
        cut = cut_report(cert_graph, certificate["source_side"])
        cut_capacity = cut["capacity"]
        if reference is not None and cut_capacity != reference["min_cut_capacity"]:
            problems.append(
                f"割容量 {cut_capacity} 不是枚举最小割容量 "
                f"{reference['min_cut_capacity']}（该割不是最小割）")

    if declared_value is not None and flow_value is not None and \
            declared_value != flow_value:
        problems.append(f"声明值 {declared_value} 与逐边流净值 {flow_value} 不等")
    if declared_value is not None and cut_capacity is not None and \
            declared_value != cut_capacity:
        problems.append(f"声明值 {declared_value} 与割容量 {cut_capacity} 不等")
    if reference is not None and declared_value is not None and \
            declared_value != reference["optimum"]:
        problems.append(f"声明值 {declared_value} 与枚举最优值 "
                        f"{reference['optimum']} 不符")

    return not problems, problems
