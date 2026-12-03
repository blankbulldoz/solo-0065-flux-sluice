from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    units: int
    path: tuple

    def describe(self):
        return {"units": self.units, "path": [arc.describe() for arc in self.path]}


@dataclass(frozen=True)
class Solution:
    value: int
    flow: dict[str, int]
    source_side: tuple[str, ...]
    steps: tuple[Step, ...]

    def summary(self):
        return {"value": self.value, "flow": self.flow, "source_side": list(self.source_side),
                "step_count": len(self.steps)}
