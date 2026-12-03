import json

from ..graph.compile import compile_graph
from ..graph.errors import MissingError
from ..graph.identity import address, canonical, graph_id
from .atomic import replace_bytes


class Vault:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def seal(self, graph):
        key = graph_id(graph)
        entry = self.directory / f"{key}.json"
        if not entry.exists():
            replace_bytes(entry, canonical(graph.document()))
        return key

    def get(self, key):
        path = self.directory / f"{address(key)}.json"
        try:
            graph = compile_graph(json.loads(path.read_bytes()))
        except FileNotFoundError as exc:
            raise MissingError("目录中没有该图") from exc
        except ValueError as exc:
            raise OSError("封存的图无法读取") from exc
        if graph_id(graph) != key:
            raise OSError("封存图摘要不匹配")
        return graph

    def list(self):
        return [{"id": path.stem, "name": self.get(path.stem).name}
                for path in sorted(self.directory.glob("[0-9a-f]" * 64 + ".json"))]
