"""The wrapper on this machine, against the stand-in sidecar, for a browser:
every request is given the `Meridian-Caller` header a sidecar would forward,
for Pat in a session at View (DESK_LEVEL to say otherwise) reading account
ACC-A (DESK_ACCOUNTS, comma-separated), the latest prices from truefx:daily
(DESK_LATEST_DATASET to name another; DESK_LATEST its price of EUR in USD).
For the browser check; never a way to run the plugin.

As the dashboard does on a plugin's host, it serves the kit's `om-live`
under `/.meridian/ui/<version>/` (fixtures/kit, meridian-ui's
src/components/om-live.js and src/lib/url.js, unchanged). And it takes what
a test tells the stand-in, under `/__standin/`: `price?amount=`, a later
price of EUR in USD; `position?account=&instrument=&quantity=`, a position
changed; `bar`, one more day of bars; `accounts?read=`, the accounts the
person may read from then on, as a deployment admin changes them;
`listing?fails=1`, the lake no longer answers its listing of datasets (0:
again). DESK_DATASETS_HELD and DESK_DATASETS_KEPT shorten, in seconds, how
long the wrapper holds and keeps that listing, for a test that waits them out.

    DESK_WEB=<built front end> python tests/dev.py [port]
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl

from meridian.pages import _serve
from meridian.testing import caller_header

sys.path.insert(0, os.path.dirname(__file__))

from standin import LATEST, Sidecar  # noqa: E402

import desk.book  # noqa: E402
from desk.book import Book  # noqa: E402
from desk.pages import pages, use  # noqa: E402


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    sidecar = Sidecar(
        entitled=os.environ.get("DESK_ENTITLED", "1") == "1",
        latest_dataset=os.environ.get("DESK_LATEST_DATASET", "truefx:daily"),
    )
    sidecar.latest = os.environ.get("DESK_LATEST", LATEST)
    sidecar.added_bars = int(os.environ.get("DESK_ADDED_BARS", "0"))
    use(sidecar.bind(Book()))
    for name in ("DATASETS_HELD", "DATASETS_KEPT"):
        if os.environ.get(f"DESK_{name}"):
            setattr(desk.book, name, float(os.environ[f"DESK_{name}"]))
    pages.web = Path(os.environ["DESK_WEB"])
    accounts = [a for a in os.environ.get("DESK_ACCOUNTS", "ACC-A").split(",") if a]
    level = os.environ.get("DESK_LEVEL", "read")

    def caller(read: list[str]) -> bytes:
        return caller_header(level, read=read, subject="local|pat", display_name="Pat Example").encode()

    header = [caller(accounts)]
    app = pages.app(sidecar)

    kit = Path(__file__).parent / "fixtures" / "kit"

    async def said(send, status: int, body: bytes, kind: str) -> None:
        headers = [(b"content-type", kind.encode()), (b"content-length", str(len(body)).encode())]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def with_caller(scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            if path.startswith("/.meridian/ui/"):
                found = kit / path.split("/", 4)[4]
                if found.suffix == ".js" and found.is_file():
                    return await said(send, 200, found.read_bytes(), "text/javascript")
                return await said(send, 404, b"not served here", "text/plain")
            if path.startswith("/__standin/"):
                asked = dict(parse_qsl(scope["query_string"].decode()))
                told = path.rsplit("/", 1)[1]
                if told == "price":
                    sidecar.price(asked["amount"])
                elif told == "position":
                    sidecar.position(asked["account"], asked["instrument"], asked["quantity"])
                elif told == "bar":
                    sidecar.bar()
                elif told == "listing":
                    sidecar.unlisted = asked.get("fails") == "1"
                elif told == "accounts":
                    header[0] = caller([a for a in asked.get("read", "").split(",") if a])
                return await said(send, 200, b"told", "text/plain")
            scope = dict(scope, headers=[*scope["headers"], (b"meridian-caller", header[0])])
        await app(scope, receive, send)

    async def run() -> None:
        _serve(with_caller, port, asyncio.get_running_loop(), pages.max_body)
        print(f"dev: http://127.0.0.1:{port}/", flush=True)
        await asyncio.Event().wait()

    asyncio.run(run())


if __name__ == "__main__":
    main()
