from ..engine.probe import probe
from ..engine.replay import frame
from ..engine.solve import solve
from ..evidence.certificate import issue, verify
from ..evidence.cuts import cut
from ..evidence.decompose import decompose
from ..evidence.target import evaluate
from ..graph.compile import compile_graph
from ..graph.edits import revised
from ..graph.errors import InputError, MissingError
from ..graph.fields import fields
from .attribution import DEFAULT_BUDGET, attribute, parse_budget
from .compare import comparison
from .samples import SAMPLES


class Operations:
    def __init__(self, vault):
        self.vault = vault

    def samples(self, data):
        fields(data, "", "样例查询")
        return [{"sample": key, "name": graph.name} for key, graph in SAMPLES.items()]

    def load_sample(self, data):
        fields(data, "sample", "样例请求")
        key = data["sample"]
        if not isinstance(key, str) or key not in SAMPLES:
            raise MissingError("没有该合成样例")
        return self.sealed(SAMPLES[key])

    def sealed(self, graph):
        return {"id": self.vault.seal(graph), "graph": graph.document()}

    def ingest(self, data):
        return self.sealed(compile_graph(data))

    def catalog(self, data):
        fields(data, "", "图目录查询")
        return self.vault.list()

    def document(self, data):
        fields(data, "id", "读取请求")
        return {"id": data["id"], "graph": self.vault.get(data["id"]).document()}

    def calculate(self, data):
        fields(data, "id", "求解请求")
        graph = self.vault.get(data["id"])
        result = solve(graph)
        return result.summary() | {"cut": cut(graph, result.source_side)}

    def replay(self, data):
        fields(data, "id step", "回放请求")
        graph = self.vault.get(data["id"])
        return frame(graph, solve(graph), data["step"])

    def inspect(self, data):
        fields(data, "id step edge", "边探针请求")
        graph = self.vault.get(data["id"])
        return probe(graph, solve(graph), data["step"], data["edge"])

    def dissect(self, data):
        fields(data, "id flow", "分解请求")
        graph = self.vault.get(data["id"])
        flow = solve(graph).flow if data["flow"] is None else data["flow"]
        return decompose(graph, flow)

    def choose_cut(self, data):
        fields(data, "id source_side", "割请求")
        return cut(self.vault.get(data["id"]), data["source_side"])

    def compare(self, data):
        if isinstance(data, dict) and "after" in data:
            fields(data, "id after", "封存图对照")
            return comparison(self.vault.get(data["id"]), self.vault.get(data["after"]))
        if not isinstance(data, dict) or "id" not in data or "edits" not in data:
            raise InputError("容量对照需要字段：id edits")
        extras = set(data) - {"id", "edits", "budget", "recompute_budget",
                               "max_recomputes", "attribution"}
        if extras:
            raise InputError("容量对照仅接受字段：id edits，可选 budget")
        before = self.vault.get(data["id"])
        edits = data["edits"]
        after = revised(before, edits)
        report = comparison(before, after)
        self.vault.seal(after)
        budget = self._attribution_budget(data)
        if budget is None and data.get("attribution"):
            flag = data["attribution"]
            budget = parse_budget(flag if type(flag) is int else DEFAULT_BUDGET)
        if budget is not None:
            report["attribution"] = attribute(before, edits, budget, root=report,
                                              seal=self.vault.seal)
        return report

    def attribute(self, data):
        if not isinstance(data, dict) or "id" not in data or "edits" not in data:
            raise InputError("归因请求需要字段：id edits")
        if set(data) - {"id", "edits", "budget", "recompute_budget",
                        "max_recomputes", "attribution"}:
            raise InputError("归因请求仅接受字段：id edits，可选 budget")
        before = self.vault.get(data["id"])
        edits = data["edits"]
        after = revised(before, edits)
        report = comparison(before, after)
        self.vault.seal(after)
        budget = self._attribution_budget(data, default=DEFAULT_BUDGET)
        attribution_report = attribute(before, edits, budget, root=report,
                                       seal=self.vault.seal)
        # 既支持 data['attribution'] 的嵌套读法，也支持直接读取报告字段。
        return {**report, "attribution": attribution_report, **attribution_report}

    @staticmethod
    def _attribution_budget(data, default=None):
        for key in ("budget", "recompute_budget", "max_recomputes"):
            if key in data:
                return parse_budget(data[key], default=default)
        return default

    def export(self, data):
        fields(data, "id", "证书请求")
        graph = self.vault.get(data["id"])
        return issue(graph, solve(graph))

    def verify(self, data):
        graph, value, bound = verify(data)
        return {"id": self.vault.seal(graph), "value": value, "cut": bound, "valid": True}

    def target(self, data):
        fields(data, "id step source_side requested", "目标请求")
        graph = self.vault.get(data["id"])
        return evaluate(graph, solve(graph), data["step"], data["source_side"], data["requested"])
