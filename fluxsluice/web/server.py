import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from ..graph.errors import InputError, MissingError
from ..workspace.operations import Operations
from ..workspace.vault import Vault
from .protocol import TEMPORAL_BODY_LIMIT, read_json
from .routes import LARGE_BODY_ROUTES, PREFIX, ROUTES

STATIC = Path(__file__).resolve().parents[2] / "site"
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def send_content(self, status, content_type, body, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data, headers=()):
        self.send_content(status, "application/json", json.dumps(data, ensure_ascii=True).encode(), headers)

    def serve_request(self, method):
        try:
            path = urlsplit(self.path).path
            if path.startswith(PREFIX):
                route = ROUTES.get(path[len(PREFIX):])
                if route is None:
                    raise MissingError("没有该接口")
                expected, operation = route
                if method != expected:
                    self.json(405, {"error": "接口不支持该请求方法"}, [("Allow", expected)])
                    return
                if method == "POST":
                    route_name = path[len(PREFIX):]
                    limit = TEMPORAL_BODY_LIMIT if route_name in LARGE_BODY_ROUTES else None
                    data = read_json(self, limit) if limit is not None else read_json(self)
                else:
                    data = {}
                self.json(200, getattr(self.server.operations, operation)(data))
                return
            if method == "GET":
                name = "index.html" if path == "/" else path.removeprefix("/")
                file = STATIC / name
                if Path(name).name == name and file.suffix in MIME and file.is_file():
                    self.send_content(200, MIME[file.suffix], file.read_bytes())
                    return
            raise MissingError("没有该页面")
        except InputError as exc:
            self.json(422, {"error": str(exc)})
        except MissingError as exc:
            self.json(404, {"error": str(exc)})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except OSError:
            logging.exception("图目录读写失败")
            self.json(500, {"error": "图目录读写失败"})

    def do_GET(self):
        self.serve_request("GET")

    def do_POST(self):
        self.serve_request("POST")

    def log_message(self, pattern, *arguments):
        logging.info(pattern, *arguments)


def create_server(host, port, data):
    operations = Operations(Vault(data))
    server = ThreadingHTTPServer((host, port), Handler)
    server.operations = operations
    return server
