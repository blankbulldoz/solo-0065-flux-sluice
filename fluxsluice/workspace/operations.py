from ..engine.continuation import resume
from ..engine.probe import probe
from ..engine.replay import frame
from ..engine.solve import solve
from ..evidence.certificate import issue, verify_document
from ..evidence.cuts import cut
from ..evidence.decompose import decompose
from ..evidence.handoff import issue as issue_handoff
from ..evidence.target import evaluate
from ..graph.compile import compile_graph
from ..graph.edits import revised
from ..graph.errors import InputError, MissingError
from ..graph.fields import fields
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
        fields(data, "id edits", "容量对照")
        before = self.vault.get(data["id"])
        after = revised(before, data["edits"])
        report = comparison(before, after)
        self.vault.seal(after)
        return report

    def export(self, data):
        fields(data, "id", "证书请求")
        graph = self.vault.get(data["id"])
        return issue(graph, solve(graph))

    def handoff(self, data):
        fields(data, "id breakpoint source_side", "交接证据请求")
        graph = self.vault.get(data["id"])
        return issue_handoff(graph, solve(graph), data["breakpoint"], data["source_side"])

    def verify(self, data):
        outcome = verify_document(data)
        graph = outcome["graph"]
        sealed = self.vault.seal(graph)
        if "cut" in outcome:
            return {"id": sealed, "value": outcome["value"], "cut": outcome["cut"],
                    "lower": outcome["lower"], "upper": outcome["upper"]["capacity"],
                    "closed": True, "valid": True}
        return {"id": sealed, "value": outcome["lower"], "cut": outcome["upper"],
                "lower": outcome["lower"], "upper": outcome["upper"]["capacity"],
                "closed": outcome["closed"], "breakpoint": outcome["breakpoint"], "valid": True}

    def continue_handoff(self, data):
        outcome = verify_document(data)
        if "breakpoint" not in outcome:
            raise InputError("接续计算只接受未完交接证据")
        graph = outcome["graph"]
        self.vault.seal(graph)
        return resume(graph, outcome["breakpoint"], outcome["flow"], outcome["lower"])

    def target(self, data):
        fields(data, "id step source_side requested", "目标请求")
        graph = self.vault.get(data["id"])
        return evaluate(graph, solve(graph), data["step"], data["source_side"], data["requested"])
