"""有界预算下的容量编辑子组合归因。

根对照（``compare.comparison``）始终保留原图与全部编辑后两图的全量结果。
本模块在其之外，用调用者给定的预算 *有限次重算* 编辑的子组合，回答：

- 哪些子组合单独复现了全部编辑后的最大流（承载组合 / witness）；
- 哪些边在串联结构中缺一不可（三串联瓶颈的高阶互补）；
- 哪些编辑对相互放大（交互量为正）或争夺同一段剩余容量（交互量为负，替代）；
- 每个已测组合的最大流、逐边变化与候选割，以及可凭图地址独立复算的封存图。

口径约定：

- 编辑先按边标识规范化排序，子集用位掩码表示；请求中编辑列表的顺序不影响结论。
- 预算只统计根两图之外的子组合求解次数；原图（空集）与全部编辑（全集）
  直接复用根对照的已知值，不占用预算。
- 未测组合只出现在 ``untested`` 中且不带任何数值；绝不以零变化代替未测。
- 所有结论都由已测记录推导；预算耗尽时报告 ``budget_exhausted=True``，
  已列证据每条都带内容地址，可经 ``solve`` / ``compare`` 复算。
"""

from itertools import combinations

from ..engine.solve import solve
from ..evidence.cuts import cut
from ..evidence.decompose import decompose
from ..graph.edits import revised
from ..graph.errors import InputError
from ..graph.fields import MAX_CAPACITY, integer
from ..graph.identity import graph_id
from .compare import change_rows, comparison

SCHEMA = "fluxsluice-attribution/1"
MAX_ATTRIBUTION_EDITS = 18
MAX_BUDGET = 1024
DEFAULT_BUDGET = 12
# 未测组合只保留最有解释价值的前若干条明细；精确数量始终在 untested_count。
UNTESTED_DETAIL_LIMIT = 64


def _popcount(mask):
    return mask.bit_count() if hasattr(int, "bit_count") else bin(mask).count("1")


def build_schedule(k, edge_ids, graph, path_sets):
    """构造确定性的子组合探测优先级序列（掩码），不含空集与全集锚点。

    排序体现“预算内优先找会改变联合变化解释的组合”：

    1. 同一条原图送达路径上的编辑边组成的串联协同组：整组最先，随后是
       逐个移除成员的直接子集与组内更小组合（用于核对缺一不可）；
    2. 经同一条已使用的未改通道相连的编辑对（共享通道/替代信号）；
    3. 全部单边（按边标识规范序）；
    4. 其余组合按掩码升序补齐，保证序列覆盖全部非空真子集。

    只做组合与路径集合运算，不触发任何最大流重算；结果与编辑列表顺序无关。
    """
    all_mask = (1 << k) - 1
    index = {edge_id: i for i, edge_id in enumerate(edge_ids)}
    edited = set(edge_ids)
    sequence = []
    seen = set()

    def emit(mask):
        if mask <= 0 or mask >= all_mask:
            return
        if mask not in seen:
            seen.add(mask)
            sequence.append(mask)

    def mask_of(edge_set):
        mask = 0
        for edge_id in edge_set:
            mask |= 1 << index[edge_id]
        return mask

    # Tier 1：原图送达路径上的串联编辑组。
    serial_groups = set()
    for path in path_sets:
        group = mask_of(edge_id for edge_id in edge_ids if edge_id in path)
        if _popcount(group) >= 2:
            serial_groups.add(group)
    for group in sorted(serial_groups, key=lambda mask: (-_popcount(mask), mask)):
        emit(group)
        members = [i for i in range(k) if group & (1 << i)]
        for i in members:  # 先测“移除一个成员”的直接子集，核对必要性
            emit(group ^ (1 << i))
        for size in range(_popcount(group) - 2, 0, -1):
            for combo in combinations(members, size):
                emit(sum(1 << i for i in combo))

    # Tier 2：共享同一条已用未改通道的编辑对（竞争/替代）。
    channels = [edge.id for edge in graph.edges if edge.id not in edited]
    for i in range(k):
        for j in range(i + 1, k):
            ei, ej = edge_ids[i], edge_ids[j]
            for channel in channels:
                shared = (any(channel in path and ei in path for path in path_sets)
                          and any(channel in path and ej in path for path in path_sets))
                if shared:
                    emit((1 << i) | (1 << j))
                    break

    # Tier 3：单边按规范序。
    for i in range(k):
        emit(1 << i)

    # Tier 4：其余全部非空真子集按规范掩码序补齐。
    for mask in range(1, all_mask):
        emit(mask)
    return sequence


def parse_budget(value, default=DEFAULT_BUDGET):
    """校验调用者给定的重算预算；缺省使用内置保守预算。"""
    if value is None:
        return default
    return integer(value, 0, MAX_BUDGET, "归因重算预算")


def canonical_items(edits):
    """把编辑列表规范化为按边标识排序的不可变元组，并执行归因上限。"""
    if not isinstance(edits, list):
        raise InputError("容量编辑须为列表")
    items = tuple(sorted(edits, key=lambda item: item["edge"]))
    if len(items) > MAX_ATTRIBUTION_EDITS:
        raise InputError(f"子组合归因最多支持 {MAX_ATTRIBUTION_EDITS} 项编辑")
    ids = [item["edge"] for item in items]
    if len(set(ids)) != len(ids):
        raise InputError("归因编辑中的边重复")
    for item in items:
        integer(item["capacity"], 0, MAX_CAPACITY, "边容量")
    return items


def _key(edges):
    return "|".join(edges)


def _cut_brief(cut_object):
    return {"source_side": list(cut_object["source_side"]),
            "outgoing": list(cut_object["outgoing"]),
            "incoming": list(cut_object["incoming"]),
            "capacity": cut_object["capacity"]}


def attribute(before, edits, budget, root=None, seal=None):
    """返回完整归因报告（纯 JSON 数据）。

    ``root`` 是 :func:`fluxsluice.workspace.compare.comparison` 的根对照报告，
    提供空集与全集两个锚点；``seal`` 为可选的封存回调（如 ``Vault.seal``），
    每个已测子组合都会取得内容地址，便于调用方独立复算。
    """
    items = canonical_items(edits)
    k = len(items)
    budget = parse_budget(budget)
    all_mask = (1 << k) - 1
    edge_ids = [item["edge"] for item in items]
    edit_capacity = {item["edge"]: item["capacity"] for item in items}

    if root is None:
        full_graph = revised(before, list(items))
        root = comparison(before, full_graph)
        if seal is not None:
            seal(full_graph)

    base_solution = solve(before)
    base_cut = cut(before, base_solution.source_side)
    base_value = base_solution.value

    base_record = {
        "key": "", "combination": [], "edges": [], "mask": 0, "kind": "base",
        "id": root["before"], "value": root["value_before"],
        "max_flow": root["value_before"], "delta": 0,
        "cut": root["cut_before"], "changes": [], "probe": 0,
    }
    full_edges = tuple(edge_ids)
    full_record = {
        "key": _key(full_edges), "combination": list(full_edges), "edges": list(full_edges),
        "mask": all_mask, "kind": "full",
        "id": root["after"], "value": root["value_after"],
        "max_flow": root["value_after"], "delta": root["delta"],
        "cut": root["cut_after"], "changes": list(root["changes"]), "probe": None,
    }

    records = {0: base_record}
    if k >= 1:
        records[all_mask] = full_record

    # ---- 结构先验：原图净流分解给出的串行路径与饱和边（不增加重算） ----
    decomposition = decompose(before, base_solution.flow)
    path_sets = [frozenset(part["edges"]) for part in decomposition["paths"]]
    base_flow = base_solution.flow

    def mask_edges(mask):
        return tuple(edge_ids[i] for i in range(k) if mask & (1 << i))

    # 确定性优先级序列：串联协同组、共享通道对、单边、其余组合。
    schedule = build_schedule(k, edge_ids, before, path_sets)

    # ---- 预算内按优先级重算子组合；每个掩码至多求解一次 ----
    search_order = []
    spent = 0
    for chosen_mask in schedule:
        if spent >= budget:
            break
        if chosen_mask in records:
            continue
        chosen_items = [items[i] for i in range(k) if chosen_mask & (1 << i)]
        sub_graph = revised(before, chosen_items)
        sub_solution = solve(sub_graph)
        sub_cut = cut(sub_graph, sub_solution.source_side)
        graph_id_value = seal(sub_graph) if seal is not None else graph_id(sub_graph)
        chosen_edges = mask_edges(chosen_mask)
        record = {
            "key": _key(chosen_edges), "combination": list(chosen_edges),
            "edges": list(chosen_edges), "mask": chosen_mask, "kind": "subset",
            "id": graph_id_value, "value": sub_solution.value,
            "max_flow": sub_solution.value,
            "delta": sub_solution.value - base_value,
            "cut": sub_cut,
            "changes": change_rows(before, sub_graph, base_solution, sub_solution,
                                   base_cut, sub_cut),
            "probe": spent + 1,
        }
        records[chosen_mask] = record
        search_order.append(record["key"])
        spent += 1

    candidate_masks = list(range(1, all_mask)) if k >= 1 else []
    untested_masks = [mask for mask in candidate_masks if mask not in records]
    # 未测明细按探测优先级取前 N 条（即预算耗尽后最该先补算的组合）。
    untested_ordered = [mask for mask in schedule if mask not in records]
    untested_truncated = len(untested_ordered) > UNTESTED_DETAIL_LIMIT
    untested = [{"key": _key(mask_edges(mask)), "combination": list(mask_edges(mask))}
                for mask in untested_ordered[:UNTESTED_DETAIL_LIMIT]]
    budget_exhausted = spent >= budget and bool(untested_masks)
    complete = not untested_masks

    evidence = [base_record]
    evidence.extend(records[mask] for mask in candidate_masks if mask in records)
    evidence.append(full_record)

    values = {mask: record["value"] for mask, record in records.items()}
    if k == 0:
        values[all_mask] = base_value

    def record_of(mask):
        return records.get(mask, full_record if mask == all_mask else None)

    findings = []

    # ---- 两两交互：需要单边与对子都已实测 ----
    for i in range(k):
        for j in range(i + 1, k):
            single_i = 1 << i
            single_j = 1 << j
            pair_mask = single_i | single_j
            if not (pair_mask in values and single_i in values and single_j in values):
                continue
            vi, vj, vij = values[single_i], values[single_j], values[pair_mask]
            delta_i, delta_j, delta_pair = vi - base_value, vj - base_value, vij - base_value
            interaction = delta_pair - delta_i - delta_j
            if interaction > 0:
                label = "synergy"
                kind = "pair_amplification"
            elif interaction < 0:
                label = "substitution"
                kind = "pair_substitution"
            else:
                label = "additive"
                kind = "pair_additive"
            involved = [record_of(0), record_of(single_i), record_of(single_j), record_of(pair_mask)]
            cuts = _distinct_cuts(involved)
            findings.append({
                "type": kind, "label": label,
                "edges": [edge_ids[i], edge_ids[j]],
                "base_value": base_value,
                "single": {"edge": edge_ids[i], "value": vi, "delta": delta_i,
                           "key": _key((edge_ids[i],)), "id": record_of(single_i)["id"]},
                "single_other": {"edge": edge_ids[j], "value": vj, "delta": delta_j,
                                 "key": _key((edge_ids[j],)), "id": record_of(single_j)["id"]},
                "pair": {"key": _key((edge_ids[i], edge_ids[j])),
                         "combination": [edge_ids[i], edge_ids[j]],
                         "value": vij, "delta": delta_pair, "id": record_of(pair_mask)["id"]},
                "interaction": interaction,
                "candidate_cuts": cuts,
            })

    # ---- 相邻组合的边际增量（含全集相对其子集） ----
    for big in sorted(values):
        if big == 0:
            continue
        for i in range(k):
            bit = 1 << i
            if not (big & bit):
                continue
            small = big ^ bit
            if small not in values or small == 0:
                continue  # 空集->单边属于 standalone，已由证据与两两分析覆盖
            context_edges = mask_edges(small)
            joint_edges = mask_edges(big)
            marginal = values[big] - values[small]
            if marginal == 0:
                ftype, label = "zero_marginal", "冗余/替代边际"
            elif marginal > 0:
                ftype, label = "positive_marginal", "互补增广边际"
            else:
                ftype, label = "negative_marginal", "抵消边际"
            findings.append({
                "type": ftype, "family": "marginal", "label": label,
                "added": edge_ids[i], "context": list(context_edges),
                "context_key": _key(context_edges), "joint_key": _key(joint_edges),
                "context_value": values[small], "joint_value": values[big],
                "marginal": marginal,
                "context_id": record_of(small)["id"], "joint_id": record_of(big)["id"],
                "candidate_cuts": _distinct_cuts([record_of(small), record_of(big)]),
            })

    # ---- 高阶必需组：三重及以上组合，且每个移除子集都已实测 ----
    for mask in sorted(values):
        size = mask.bit_count() if hasattr(int, "bit_count") else bin(mask).count("1")
        if size < 3 or mask == 0:
            continue
        members = [i for i in range(k) if mask & (1 << i)]
        removals = []
        all_removal_measured = True
        marginals = {}
        for i in members:
            removal = mask ^ (1 << i)
            if removal not in values:
                all_removal_measured = False
                continue
            marginal = values[mask] - values[removal]
            marginals[edge_ids[i]] = marginal
            removals.append({"edge": edge_ids[i],
                             "removal_key": _key(mask_edges(removal)),
                             "removal_combination": list(mask_edges(removal)),
                             "removal_value": values[removal],
                             "removal_id": record_of(removal)["id"],
                             "marginal": marginal})
        if not all_removal_measured:
            continue
        essential = all(value > 0 for value in marginals.values())
        neutral_removals = all(item["removal_value"] == base_value for item in removals)
        group_edges = list(mask_edges(mask))
        if essential and neutral_removals:
            gtype, pattern = "series_complementarity", "three_plus_series_bottleneck"
        elif essential:
            gtype, pattern = "essential_group", "all_members_raise_flow"
        else:
            gtype, pattern = "interacting_group", "not_every_member_required"
        findings.append({
            "type": gtype, "pattern": pattern, "label": gtype,
            "edges": group_edges,
            "key": _key(group_edges), "id": record_of(mask)["id"],
            "value": values[mask], "delta": values[mask] - base_value,
            "base_value": base_value, "essential": essential,
            "removals": removals,
            "candidate_cuts": _distinct_cuts([record_of(mask)] + [record_of(mask ^ (1 << i))
                                                                    for i in members]),
        })

    # ---- 承载组合：已测且最大流等于全集终值的子组合 ----
    target_value = values[all_mask]
    carrier_masks = [mask for mask in sorted(values) if values[mask] == target_value]
    carriers = []
    for mask in carrier_masks:
        edges = list(mask_edges(mask))
        rec = record_of(mask)
        carriers.append({"key": _key(edges), "combination": edges, "id": rec["id"],
                         "value": rec["value"], "delta": rec["delta"],
                         "is_full": mask == all_mask, "probe": rec.get("probe")})
    primary_mask = min(carrier_masks, key=lambda mask: (
        mask.bit_count() if hasattr(int, "bit_count") else bin(mask).count("1"), mask))
    primary_edges = list(mask_edges(primary_mask))
    primary_record = record_of(primary_mask)

    # 主承载组合的成员必要性核对（其直接移除子集均已测时才下强结论）。
    essential_check = []
    essential_verified = True
    for i in range(k):
        if not (primary_mask & (1 << i)):
            continue
        removal = primary_mask ^ (1 << i)
        if removal not in values:
            essential_check.append({"edge": edge_ids[i], "measured": False})
            essential_verified = False
            continue
        marginal = values[primary_mask] - values[removal]
        essential_check.append({"edge": edge_ids[i], "measured": True,
                                "removal_key": _key(mask_edges(removal)),
                                "removal_value": values[removal], "marginal": marginal,
                                "required": marginal > 0})
        if marginal <= 0:
            essential_verified = False

    joint_delta = root["delta"]
    proper_carrier = primary_mask != all_mask
    series_finding = next((f for f in findings if f["type"] == "series_complementarity"
                           and set(f["edges"]) == set(primary_edges)), None)
    pair_substitution = next((f for f in findings if f["type"] == "pair_substitution"), None)
    pair_amplification = next((f for f in findings if f["type"] == "pair_amplification"), None)
    redundancy = [f for f in findings if f["type"] == "zero_marginal"]

    if joint_delta == 0:
        status = "verified"
        explanation = "no_joint_change"
        message = (f"全部 {k} 项编辑后的最大流与原图同为 {base_value}，联合净变化为 0；"
                   "已测组合中的放大/抵消/冗余关系见 findings。")
    elif series_finding is not None:
        status = "verified"
        explanation = "series_complementarity"
        message = (f"子组合 [{_key(primary_edges)}] 重算最大流 {target_value}，"
                   f"与全部编辑后的终值一致（原图 {base_value}，联合增量 {joint_delta}）；"
                   "每个成员的直接移除都使增益回落，任意一个或两个调整均无增益，"
                   f"全量增流只能归给这 {len(primary_edges)} 条串联边。")
    elif pair_substitution is not None:
        status = "verified"
        explanation = "substitution"
        ps_edges = pair_substitution["edges"]
        message = (f"[{_key(ps_edges)}] 两个单边分别把最大流从 {base_value} 提到 "
                   f"{pair_substitution['single']['value']} 与 "
                   f"{pair_substitution['single_other']['value']}，合用却只有 "
                   f"{pair_substitution['pair']['value']}（交互量 "
                   f"{pair_substitution['interaction']}）：两处改动争夺同一段剩余容量，"
                   "呈现替代/抵消；承载终值的最小组合见 carrier，共享候选割见 candidate_cuts。")
    elif pair_amplification is not None:
        status = "verified"
        explanation = "pair_amplification"
        pa_edges = pair_amplification["edges"]
        message = (f"[{_key(pa_edges)}] 合用增量超过两个单边增量之和（交互量 "
                   f"{pair_amplification['interaction']}），改动相互放大；"
                   "承载终值的子组合见 carrier。")
    elif proper_carrier and len(primary_edges) == 1:
        status = "verified"
        explanation = "single_edge_carrier"
        extra = ("；另有零边际/冗余证据，说明其余编辑在该上下文下不追加流量"
                 if redundancy else "")
        message = (f"单项编辑 {primary_edges[0]} 已使最大流达到全部编辑后的 {target_value}"
                   f"（原图 {base_value}，联合增量 {joint_delta}）{extra}。")
    elif proper_carrier and essential_verified:
        status = "verified"
        explanation = "combined_carrier"
        message = (f"子组合 [{_key(primary_edges)}] 单独达到终值 {target_value}，"
                   "且其每个成员在已测移除中都有正边际；联合变化由该组合承载。")
    elif proper_carrier:
        status = "verified"
        explanation = "witness_carrier"
        message = (f"已测子组合 [{_key(primary_edges)}] 的最大流 {target_value} 与全量终值一致"
                   f"（原图 {base_value}，联合增量 {joint_delta}），联合变化由该子组合承载；"
                   "成员必要性尚未全部核对，提高预算可补齐移除对照。")
    elif complete:
        status = "verified"
        explanation = "full_set_required"
        total_subsets = (1 << k) - 1
        message = (f"预算内已枚举全部 {total_subsets} 个非空组合；只有全部 {k} 项编辑合用才达到 "
                   f"{target_value}，联合变化归给完整编辑集。")
    else:
        status = "inconclusive"
        explanation = "not_established"
        message = (f"预算 {budget} 已用 {spent} 次重算，但已测组合中没有子组合复现全量终值 {target_value}"
                   f"（原图 {base_value}）；尚有 {len(untested_masks)} 个组合未测，不能把它们当作零变化，"
                   "请提高预算后继续归因。")

    interaction_kinds = sorted({f["type"] for f in findings})

    conclusion = {
        "status": status,
        "confidence": ("essential_verified" if essential_verified and proper_carrier
                       else "witness_only" if proper_carrier else "exhaustive" if complete
                       else "none"),
        "explanation": explanation,
        "message": message,
        "base_value": base_value,
        "full_value": target_value,
        "joint_delta": joint_delta,
        "carrier": list(primary_edges),
        "carrier_key": _key(primary_edges),
        "carrier_id": primary_record["id"],
        "carrier_value": primary_record["value"],
        "carrier_is_full": primary_mask == all_mask,
        "essential_check": essential_check,
        "interaction_kinds": interaction_kinds,
        "budget": budget,
        "recomputes": spent,
        "budget_exhausted": budget_exhausted,
        "complete": complete,
        "untested_count": len(untested_masks),
    }

    candidate_cuts = _aggregate_cuts(evidence)
    edge_links = _edge_links(before, items, evidence, candidate_cuts, edit_capacity, base_flow)

    return {
        "schema": SCHEMA,
        "base_id": root["before"],
        "full_id": root["after"],
        "edit_count": k,
        "edit_order": list(edge_ids),
        "edits": [{"edge": item["edge"], "capacity": item["capacity"]} for item in items],
        "budget": budget,
        "recomputes": spent,
        "budget_used": spent,
        "root_solves": 2,
        "budget_exhausted": budget_exhausted,
        "complete": complete,
        "value_policy": "untested_combinations_have_no_value_and_are_never_zero_filled",
        "search_order": search_order,
        "evidence": evidence,
        "combinations": evidence,
        "untested": untested,
        "untested_count": len(untested_masks),
        "untested_detail_limit": UNTESTED_DETAIL_LIMIT,
        "untested_truncated": untested_truncated,
        "tested_subset_count": spent,
        "findings": findings,
        "carriers": carriers,
        "candidate_cuts": candidate_cuts,
        "edge_links": edge_links,
        "conclusion": conclusion,
    }


def _distinct_cuts(records):
    seen = set()
    result = []
    for record in records:
        if not record:
            continue
        brief = _cut_brief(record["cut"])
        signature = (tuple(brief["source_side"]), tuple(brief["outgoing"]), tuple(brief["incoming"]))
        if signature in seen:
            continue
        seen.add(signature)
        result.append(brief)
    return result


def _aggregate_cuts(evidence):
    grouped = {}
    order = []
    for record in evidence:
        cut_object = record["cut"]
        signature = tuple(cut_object["source_side"])
        if signature not in grouped:
            grouped[signature] = {"source_side": list(cut_object["source_side"]),
                                 "outgoing": list(cut_object["outgoing"]),
                                 "incoming": list(cut_object["incoming"]),
                                 "capacity": cut_object["capacity"], "seen_in": []}
            order.append(signature)
        grouped[signature]["seen_in"].append(record["key"] or "∅")
    return [grouped[signature] for signature in sorted(order,
                                                      key=lambda sig: (grouped[sig]["capacity"], sig))]


def _edge_links(before, items, evidence, candidate_cuts, edit_capacity, base_flow):
    edited = {item["edge"] for item in items}
    cut_roles = {edge.id: [] for edge in before.edges}
    for cut_entry in candidate_cuts:
        for edge_id in cut_entry["outgoing"]:
            cut_roles[edge_id].append({"role": "outgoing", "source_side": cut_entry["source_side"],
                                       "capacity": cut_entry["capacity"], "seen_in": cut_entry["seen_in"]})
        for edge_id in cut_entry["incoming"]:
            cut_roles[edge_id].append({"role": "incoming", "source_side": cut_entry["source_side"],
                                       "capacity": cut_entry["capacity"], "seen_in": cut_entry["seen_in"]})
    changed_keys = {edge.id: [] for edge in before.edges}
    for record in evidence:
        for row in record["changes"]:
            changed_keys.setdefault(row["edge"], []).append(
                {"combination": record["key"] or "∅",
                 "capacity_after": row["capacity_after"], "flow_after": row["flow_after"],
                 "cut_after": row["cut_after"]})
    links = []
    for edge in before.edges:
        roles = cut_roles.get(edge.id, [])
        changes = changed_keys.get(edge.id, [])
        if edge.id not in edited and not roles and not changes:
            continue
        links.append({
            "edge": edge.id, "tail": edge.tail, "head": edge.head,
            "edited": edge.id in edited,
            "capacity_before": edge.capacity,
            "capacity_target": edit_capacity.get(edge.id),
            "flow_base": base_flow[edge.id],
            "cut_roles": roles,
            "changes": changes,
        })
    return links
