import hashlib
import json
import re

from .errors import InputError

ADDRESS = re.compile(r"[0-9a-f]{64}\Z")


def canonical(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def graph_id(graph):
    return hashlib.sha256(canonical(graph.document())).hexdigest()


def address(value):
    if not isinstance(value, str) or not ADDRESS.fullmatch(value):
        raise InputError("图地址须为 64 位十六进制摘要")
    return value
