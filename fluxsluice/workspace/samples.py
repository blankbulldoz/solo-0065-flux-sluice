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
    "pledge": sample("平行承诺", "s l r t", [
        ("feed", "s", "l", 6), ("lane-1", "l", "r", 4), ("lane-2", "l", "r", 3),
        ("return-way", "r", "l", 4), ("exit", "r", "t", 5), ("spill", "l", "t", 2)]),
    "deadlock": sample("守恒缺口", "s a b t", [
        ("into-a", "s", "a", 4), ("into-b", "s", "b", 2),
        ("a-to-b", "a", "b", 1), ("out-b", "b", "t", 3), ("out-a", "a", "t", 1)]),
}

# 配套样例的逐边最低承诺；未列出的边沿用零下限
SAMPLE_COMMITMENTS = {
    "pledge": [
        {"edge": "feed", "minimum": 2}, {"edge": "lane-1", "minimum": 2},
        {"edge": "exit", "minimum": 2}, {"edge": "spill", "minimum": 1}],
    # into-a 承诺 4 但 a 的全部出边容量只有 a-to-b 1 + out-a 1 = 2，
    # 每条边自身上下界都合法，联合起来却无法守恒
    "deadlock": [
        {"edge": "into-a", "minimum": 4}],
}
