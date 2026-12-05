import json

from ..graph.errors import InputError

BODY_LIMIT = 256_000
TEMPORAL_BODY_LIMIT = 4_000_000


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"JSON 字段 {key} 重复")
        result[key] = value
    return result


def read_json(request, limit=BODY_LIMIT):
    if request.headers.get_content_type() != "application/json":
        raise InputError("请求须使用 application/json")
    try:
        size = int(request.headers.get("Content-Length", "0"))
        if not 0 < size <= limit:
            raise InputError(f"JSON 请求大小须为 1 至 {limit} 字节")
        return json.loads(request.rfile.read(size).decode("utf-8"), object_pairs_hook=unique_fields)
    except InputError:
        raise
    except (ValueError, RecursionError) as exc:
        raise InputError("请求正文不是合法 JSON") from exc
