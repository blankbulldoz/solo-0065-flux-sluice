from ..engine.solve import solve
from ..evidence.cuts import cut
from ..graph.errors import InputError
from ..graph.identity import graph_id


def change_rows(before, after, left, right, left_cut, right_cut):
    """逐边对齐两份同拓扑图的容量、流与割归属，只返回发生变化的行。"""
    rows = []
    for old, new in zip(before.edges, after.edges):
        key = old.id
        row = {"edge": key, "capacity_before": old.capacity, "capacity_after": new.capacity,
               "flow_before": left.flow[key], "flow_after": right.flow[key],
               "cut_before": key in left_cut["outgoing"], "cut_after": key in right_cut["outgoing"]}
        if old.capacity != new.capacity or left.flow[key] != right.flow[key] or row["cut_before"] != row["cut_after"]:
            rows.append(row)
    return rows


def comparison(before, after):
    if before.topology() != after.topology():
        raise InputError("只能对照源汇、节点和边身份均一致的图")
    left = solve(before)
    right = solve(after)
    left_cut = cut(before, left.source_side)
    right_cut = cut(after, right.source_side)
    rows = change_rows(before, after, left, right, left_cut, right_cut)
    return {"before": graph_id(before), "after": graph_id(after), "value_before": left.value,
            "value_after": right.value, "delta": right.value - left.value, "cut_before": left_cut,
            "cut_after": right_cut, "changes": rows}
