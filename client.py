"""Cliente de referência. Usa só a biblioteca padrão, inclusive no outro PC."""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("message", nargs="?")
    parser.add_argument("--port", type=int, default=18741)
    parser.add_argument("--key", default=str(uuid4()))
    parser.add_argument("--id")
    parser.add_argument("--wait", type=int, default=330)
    parser.add_argument(
        "--token-file",
        type=Path,
        default=Path(__file__).resolve().parent / ".runtime" / "client.token",
    )
    args = parser.parse_args()
    if not args.message and not args.id:
        parser.error("Informe uma mensagem ou --id.")
    token = os.getenv("OPENIA_CLIENT_TOKEN") or args.token_file.read_text().strip()
    http = build_opener(ProxyHandler({}), NoRedirect())

    def call(path, data=None):
        headers = {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        }
        if data:
            headers["Idempotency-Key"] = args.key
        req = Request(f"http://127.0.0.1:{args.port}/v1/jobs" + path, data, headers)
        with http.open(req, timeout=15) as res:
            return json.load(res)

    uid = args.id
    if not uid:
        print("Idempotency-Key", args.key, file=sys.stderr, flush=True)
        uid = call("", json.dumps({"message": args.message}).encode())["id"]
    print("ID", uid, file=sys.stderr, flush=True)
    deadline = time.monotonic() + args.wait
    while True:
        job = call("/" + uid)
        if job["status"] in {"done", "failed"} or time.monotonic() >= deadline:
            print(json.dumps(job, ensure_ascii=not sys.stdout.isatty()))
            return {"done": 0, "failed": 1}.get(job["status"], 2)
        time.sleep(1)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except HTTPError as exc:
        sys.exit(f"HTTP {exc.code}. Verifique a chave, o token e o corpo.")
    except (URLError, OSError):
        sys.exit("Verifique o arquivo do token, a porta e se a API está em execução.")
