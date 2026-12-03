from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fluxsluice.web.server import create_server


@contextmanager
def running(directory):
    with create_server('127.0.0.1', 0, Path(directory)) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.03}, daemon=True)
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


class Client:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}'

    def request(self, route, payload=None, status=200):
        body = None if payload is None else json.dumps(payload).encode()
        request = Request(self.base + route, data=body, headers={'Content-Type': 'application/json'})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.status == status, (route, response.status, response.read())
            if response.headers.get_content_type() == 'application/json':
                return json.load(response)
            return response.read().decode()

    def call(self, route, payload=None, status=200):
        return self.request('/sluice/v1/' + route, payload, status)

    def sample(self, key='ladder'):
        return self.call('sample', {'sample': key})
