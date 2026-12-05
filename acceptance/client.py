"""回环 HTTP 客户端与被测服务的生命周期。

验收只走 README 公布的 ``/sluice/v1/`` 公开接口；每个验收运行启动
两个真实的标准库 HTTP 服务实例：主实例使用一次性临时图目录，
“另一实例”核验使用另一个空临时目录，从而保证干净目录可运行、
不依赖仓库里的 ``.fluxsluice-data`` 或任何既有状态。
"""

from contextlib import contextmanager
import json
from pathlib import Path
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fluxsluice.web.server import create_server


class ApiError(RuntimeError):
    def __init__(self, status, payload):
        super().__init__(f"HTTP {status}: {payload}")
        self.status = status
        self.payload = payload


class Client:
    def __init__(self, base_url, timeout=10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @classmethod
    def for_port(cls, port):
        return cls(f"http://127.0.0.1:{port}")

    def _request(self, route, payload=None, method="POST"):
        url = f"{self.base_url}/sluice/v1/{route}"
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8"} if body is not None else {}
        request = Request(url, data=body, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=self.timeout)
        except HTTPError as exc:
            response = exc
        except URLError as exc:  # 服务未起来等传输问题
            raise ApiError(0, {"error": f"无法连接 {url}: {exc}"}) from exc
        raw = response.read()
        content_type = response.headers.get_content_type()
        if content_type == "application/json":
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                raise ApiError(response.status, {"error": f"非 JSON 响应: {raw[:200]!r}"}) from exc
        else:
            parsed = raw.decode("utf-8", errors="replace")
        return response.status, parsed

    def call(self, route, payload=None, method="POST"):
        """成功（2xx）返回 JSON；合同错误抛 :class:`ApiError`。"""
        status, body = self._request(route, payload, method)
        if not 200 <= status < 300:
            raise ApiError(status, body)
        return body

    def try_call(self, route, payload=None, method="POST"):
        """返回 ``(status, body)``，不抛 HTTP 错误，用于负向用例。"""
        return self._request(route, payload, method)

    def get(self, route):
        return self.call(route, None, method="GET")


@contextmanager
def running_server(data_dir, host="127.0.0.1", port=0):
    """启动一个绑定回环随机端口的矩渠服务，退出时干净关闭。"""
    data_path = Path(data_dir)
    data_path.mkdir(parents=True, exist_ok=True)
    server = create_server(host, port, data_path)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    client = Client.for_port(server.server_port)
    try:
        yield client, server
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
