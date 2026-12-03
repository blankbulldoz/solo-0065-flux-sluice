from collections import deque


def outgoing_edges(graph):
    outgoing = {node: [] for node in graph.nodes}
    for edge in graph.edges:
        outgoing[edge.tail].append(edge)
    return outgoing


def positive_path(outgoing, remaining, source, sink):
    queue = deque([source])
    parent = {source: None}
    while queue and sink not in parent:
        for edge in outgoing[queue.popleft()]:
            if remaining[edge.id] > 0 and edge.head not in parent:
                parent[edge.head] = edge
                queue.append(edge.head)
    if sink not in parent:
        raise RuntimeError("守恒路径分解无法达到汇点")
    path = []
    while (edge := parent[sink]) is not None:
        path.append(edge)
        sink = edge.tail
    return list(reversed(path))


def positive_cycle(outgoing, remaining, start):
    seen = {}
    edges = []
    node = start
    while node not in seen:
        seen[node] = len(edges)
        edge = next(edge for edge in outgoing[node] if remaining[edge.id] > 0)
        node = edge.head
        edges.append(edge)
    return edges[seen[node]:]
