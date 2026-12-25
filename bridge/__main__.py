import argparse
import os
import secrets
import socket

import uvicorn

from bridge.api import create_app
from bridge.store import DATA, Queue
from bridge.worker import Runner, verify_login


def main():
    parser = argparse.ArgumentParser(description="API local de texto")
    parser.add_argument("--mode", choices=["automatic", "work"], default="automatic")
    parser.add_argument("--port", type=int, default=18741)
    args = parser.parse_args()
    queue = Queue()
    path = DATA / "client.token"
    if not path.exists():
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "w"
        ) as file:
            file.write(secrets.token_urlsafe(36))
    runner = None
    if args.mode == "automatic":
        verify_login()
        runner = Runner(queue)
    app = create_app(queue, path.read_text().strip(), {"127.0.0.1"}, runner)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", args.port))
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            server_header=False,
            limit_concurrency=40,
        )
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
