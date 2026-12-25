"""Ponto de entrada STDIO para diretórios de trabalho arbitrários."""

from bridge.mcp_server import make_server
from bridge.store import Queue

if __name__ == "__main__":
    make_server(Queue()).run(transport="stdio")
