import asyncio

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from bridge.dot_app import create_dot_app
from bridge.store import Queue


def test_mcp_streamable_http_client(tmp_path):
    queue = Queue(tmp_path / "sdk.sqlite3")
    app = create_dot_app(
        queue,
        object(),
        lambda token: "owner",
        "https://example.com/mcp",
        "https://issuer.example",
        False,
    )

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            headers={"Authorization": "Bearer test"},
        ) as http:
            async with streamable_http_client(
                "http://localhost/mcp", http_client=http
            ) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    initialized = await session.initialize()
                    assert initialized.serverInfo.name == "openia-dot"
                    tools = await session.list_tools()
                    assert "reservar_pedido" in {t.name for t in tools.tools}
                    uid, _ = queue.submit("sdk", "hello")
                    res = await session.call_tool("reservar_pedido", {"id": uid})
                    assert not res.isError
                    assert res.structuredContent["job"]["id"] == uid

    asyncio.run(run())
