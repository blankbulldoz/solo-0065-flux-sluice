"""离散时段送达求解子系统。

公开入口：

- :func:`compile_plan` 校验并规范化时段计划；
- :func:`solve_plan` 求时间展开整数最大流并产出可核对计划与最优性证书；
- :func:`verify_document` 独立核验证书；
- :data:`SCENARIOS` / :func:`build_plan` 内置错峰与库存场景；
- :func:`static_merge_solve` 给出静态合并口径的对照结果。
"""

from .compile import compile_plan
from .model import CERT_FORMAT, PLAN_FORMAT, TemporalPlan
from .scenarios import SCENARIOS, build_plan, static_merge_solve
from .solver import solve_plan
from .verify import verify_document

__all__ = [
    "compile_plan",
    "solve_plan",
    "verify_document",
    "SCENARIOS",
    "build_plan",
    "static_merge_solve",
    "TemporalPlan",
    "PLAN_FORMAT",
    "CERT_FORMAT",
]


def solve_document(data):
    """编译计划文档并求解，返回证书式报告。"""
    return solve_plan(compile_plan(data))
