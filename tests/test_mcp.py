import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from bridge.store import Queue


def test_stdio(tmp_path):
    path = tmp_path / "data.sqlite3"
    q = Queue(path)
    uid, _ = q.submit("first", "texto")
    uid2, _ = q.submit("second", "fora do escopo")
    program = """from bridge.mcp_server import make_server
from bridge.store import Queue
from pathlib import Path
import sys
make_server(Queue(Path(sys.argv[1]))).run()"""

    async def call():
        params = StdioServerParameters(
            command=sys.executable, args=["-c", program, str(path)]
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {t.name for t in tools.tools} == {
                    "situacao",
                    "reservar",
                    "concluir",
                    "recusar",
                }
                for tool in ("concluir", "recusar"):
                    r = await session.call_tool("reservar", {})
                    job = r.structuredContent["job"]
                    args = {"id": job["id"], "ticket": job["ticket"]}
                    if tool == "concluir":
                        args["resposta"] = "resultado"
                    assert not (await session.call_tool(tool, args)).isError
                assert (await session.call_tool("reservar", {})).structuredContent[
                    "job"
                ] is None

    asyncio.run(call())
    assert q.get(uid)["result"] == "resultado"
    assert q.get(uid2)["error"] == "out_of_scope"
