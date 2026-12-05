from .residual import Residual
from .solve import advance


def describe_steps(steps):
    return [{"units": step.units,
             "path": [{"edge": arc.edge.id, "direction": arc.direction} for arc in step.path]}
            for step in steps]


def resume(graph, breakpoint_index, seed_flow, lower_value):
    """从已核验的断点可行流继续，续算步号紧接断点之后。"""
    residual = Residual(graph, seed_flow)
    solution = advance(graph, residual, [], lower_value)
    return {
        "breakpoint": breakpoint_index,
        "lower": lower_value,
        "upper": solution.value,
        "value": solution.value,
        "flow": solution.flow,
        "source_side": list(solution.source_side),
        "step_count": breakpoint_index + len(solution.steps),
        "continued_step_count": len(solution.steps),
        "continued_steps": describe_steps(solution.steps),
    }
