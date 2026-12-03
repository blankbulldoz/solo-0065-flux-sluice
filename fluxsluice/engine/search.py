from collections import deque


def explore(residual, source, target=None):
    parents = {source: None}
    queue = deque([source])
    while queue:
        for arc in residual.from_node(queue.popleft()):
            if arc.head in parents:
                continue
            parents[arc.head] = arc
            if arc.head == target:
                return parents
            queue.append(arc.head)
    return parents


def path_to(parents, target):
    if target not in parents:
        return ()
    reverse = []
    while (arc := parents[target]) is not None:
        reverse.append(arc)
        target = arc.tail
    return tuple(reversed(reverse))
