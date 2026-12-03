import argparse
from pathlib import Path

from .web.server import create_server


def main():
    parser = argparse.ArgumentParser(description="启动矩渠计算工作台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8846)
    parser.add_argument("--data", type=Path, default=Path(".fluxsluice-data"))
    args = parser.parse_args()
    with create_server(args.host, args.port, args.data) as server:
        print(f"矩渠工作台 http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
