from ..graph.compile import compile_graph


def sample(name, nodes, edges):
    return compile_graph({"name": name, "nodes": nodes.split(), "source": "s", "sink": "t",
                          "edges": [{"id": key, "tail": tail, "head": head, "capacity": cap}
                                    for key, tail, head, cap in edges]})


SAMPLES = {
    "sand": sample("砂纹分流", "s a b c t", [
        ("feed-a", "s", "a", 8), ("feed-b", "s", "b", 5), ("cross", "a", "b", 2),
        ("ridge", "a", "c", 4), ("spill", "b", "c", 5), ("exit-c", "c", "t", 6),
        ("exit-b", "b", "t", 3), ("exit-a", "a", "t", 1)]),
    "ladder": sample("改道梯", "s a b c d t", [
        ("e1", "s", "a", 1), ("e2", "s", "b", 1), ("e3", "a", "c", 1),
        ("e4", "a", "d", 1), ("e5", "b", "c", 1), ("e6", "c", "t", 1),
        ("e7", "d", "t", 1)]),
    "corridor": sample("相向廊", "s l r t", [
        ("s0", "s", "l", 6), ("way-1", "l", "r", 2), ("way-2", "l", "r", 3),
        ("way-back", "r", "l", 4), ("gate", "r", "t", 4), ("dry", "l", "t", 0)]),
}
