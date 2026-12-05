"""可复算的验收网络目录。

每个用例都是固定的小整数图（容量小到可以全量枚举），输入即下面的
图文档；运行器会把实际提交的图、枚举参照和接口观测原样落盘到
``acceptance-results/<run>/cases/<key>/``，因此任何人都能用
``python3 acceptance/run_acceptance.py --case <key>`` 复算。

专项覆盖与用户要求一一对应：

* ``two-min-cuts``        两个（实际四个）最小割都合法，割身份不唯一；
* ``alt-flows``           同值 2 存在两个不同合法最优流（差一个相向边环流），
                          且它本身也有两个最小割；
* ``parallel-opposite``   两条同向平行原边与一对相向原边并存；
* ``identity-swap``       标称值不变、把流量挂到换错的边身份上的证书，
                          互换后立即越过容量界；
* ``disconnected``         无边断开图，最优值 0、所有源侧都是最小割；
* ``ladder/corridor/sand`` 仓库现有三个代表性样例，作为回归参照。
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Forgery:
    """一张定向伪造证书的构造方式。

    kind:
      ``swap``         交换证书 flow 中两条边的流量值（换错边身份）；
      ``graph_id``     把图地址改成全 0；
      ``value_up``     声明值加 1，流与割不动；
      ``drop_key``     从 flow 删除一个边键；
      ``cut_nonmin``   换成枚举到的非最小割（没有则用含汇点的非法源侧）。
    """

    kind: str
    label: str
    edges: tuple[str, ...] = ()
    edge: str | None = None
    must_reject: bool = True


@dataclass(frozen=True)
class CaseSpec:
    key: str
    title: str
    source: str                      # "graph" 或 "sample"
    tags: tuple[str, ...] = ()
    sample: str | None = None
    graph: dict | None = None
    hand_optimum: int | None = None  # 人工复算的最优值，用来校验枚举参照本身
    min_cuts_at_least: int = 1
    distinct_max_flows_at_least: int = 1
    require_parallel: bool = False
    require_opposite: bool = False
    require_reverse_step: bool = False
    forgeries: tuple[Forgery, ...] = field(default_factory=tuple)


def _graph(name, nodes, edges, source="s", sink="t"):
    return {
        "name": name,
        "source": source,
        "sink": sink,
        "nodes": list(nodes),
        "edges": [
            {"id": eid, "tail": tail, "head": head, "capacity": cap}
            for eid, tail, head, cap in edges
        ],
    }


# ---------------------------------------------------------------------------
# 专项网络
# ---------------------------------------------------------------------------

two_min_cuts = CaseSpec(
    key="two-min-cuts",
    title="双闸菱形：四个源侧都是容量 2 的最小割",
    source="graph",
    tags=("two-min-cuts", "cut-direction"),
    graph=_graph(
        "双割菱形",
        ["s", "a", "b", "t"],
        [
            ("sa", "s", "a", 1),
            ("at", "a", "t", 1),
            ("sb", "s", "b", 1),
            ("bt", "b", "t", 1),
        ],
    ),
    hand_optimum=2,
    min_cuts_at_least=2,
)

alt_flows = CaseSpec(
    key="alt-flows",
    title="同值异流：菱形加相向边对，最优流可带 1 单位环流",
    source="graph",
    tags=("alternative-flows", "opposite-edges", "two-min-cuts", "circulation"),
    graph=_graph(
        "异流环流",
        ["s", "a", "b", "t"],
        [
            ("sa", "s", "a", 1),
            ("at", "a", "t", 1),
            ("sb", "s", "b", 1),
            ("bt", "b", "t", 1),
            ("ab", "a", "b", 1),
            ("ba", "b", "a", 1),
        ],
    ),
    hand_optimum=2,
    min_cuts_at_least=2,
    distinct_max_flows_at_least=2,
    require_opposite=True,
    forgeries=(
        Forgery("swap", "把 at 与 ab 的流量身份互换（界内但破坏 b 守恒）",
                edges=("at", "ab")),
    ),
)

parallel_opposite = CaseSpec(
    key="parallel-opposite",
    title="平行边与相向原边并存：m→n 两条平行边加 n→m 原边",
    source="graph",
    tags=("parallel-edges", "opposite-edges", "identity"),
    graph=_graph(
        "平行相向廊",
        ["s", "m", "n", "t"],
        [
            ("feed", "s", "m", 2),
            ("pa", "m", "n", 1),
            ("pb", "m", "n", 2),
            ("opp", "n", "m", 2),
            ("exit", "n", "t", 3),
            ("spur", "m", "t", 1),
        ],
    ),
    hand_optimum=2,
    require_parallel=True,
    require_opposite=True,
)

identity_swap = CaseSpec(
    key="identity-swap",
    title="换错边身份：lane-slow 被写入 lane-fast 的 3 单位（容量只有 1）",
    source="graph",
    tags=("swapped-edge-identity", "forged-certificate", "two-min-cuts"),
    graph=_graph(
        "身份互换闸",
        ["s", "a", "t"],
        [
            ("main", "s", "a", 4),
            ("lane-fast", "a", "t", 3),
            ("lane-slow", "a", "t", 1),
        ],
    ),
    hand_optimum=4,
    min_cuts_at_least=2,
    forgeries=(
        Forgery("swap", "交换 lane-fast(3) 与 lane-slow(1) 的流量值："
                        "lane-slow 收到 3 超过容量 1",
                edges=("lane-fast", "lane-slow")),
    ),
)

disconnected = CaseSpec(
    key="disconnected",
    title="无边断开图：最优值 0，零流与所有源侧割互相印证",
    source="graph",
    tags=("zero-flow", "disconnected"),
    graph=_graph("断流空图", ["s", "a", "t"], []),
    hand_optimum=0,
    min_cuts_at_least=2,
)

# ---------------------------------------------------------------------------
# 仓库现有代表性样例（经公开 sample 接口装载）
# ---------------------------------------------------------------------------

sample_ladder = CaseSpec(
    key="sample-ladder",
    title="现有样例·改道梯：第 2 步反向使用 e3 重排既有流，最大流 2",
    source="sample",
    sample="ladder",
    tags=("representative-sample", "reverse-augmentation"),
    hand_optimum=2,
    require_reverse_step=True,
)

sample_corridor = CaseSpec(
    key="sample-corridor",
    title="现有样例·相向廊：平行边、相向原边、零容量边，最大流 4",
    source="sample",
    sample="corridor",
    tags=("representative-sample", "parallel-edges", "opposite-edges",
          "zero-capacity", "alternative-flows"),
    hand_optimum=4,
    require_parallel=True,
    require_opposite=True,
    distinct_max_flows_at_least=2,
)

sample_sand = CaseSpec(
    key="sample-sand",
    title="现有样例·砂纹分流：8 边 5 节点、容量至 8 的较大枚举回归",
    source="sample",
    sample="sand",
    tags=("representative-sample", "larger-enumeration"),
    # 人工复算：s 出边 8+5=13；t 入边 6+3+1=10。
    # 枚举参照给出权威值，这里只锁一个独立手算下界/上界区间由运行器核对。
    hand_optimum=None,
)

CASES: tuple[CaseSpec, ...] = (
    two_min_cuts,
    alt_flows,
    parallel_opposite,
    identity_swap,
    disconnected,
    sample_ladder,
    sample_corridor,
    sample_sand,
)

CASE_BY_KEY = {case.key: case for case in CASES}


def select_cases(keys):
    if not keys:
        return list(CASES)
    selected = []
    for key in keys:
        if key not in CASE_BY_KEY:
            raise KeyError(f"未知验收用例 {key!r}；可选: {', '.join(CASE_BY_KEY)}")
        selected.append(CASE_BY_KEY[key])
    return selected
