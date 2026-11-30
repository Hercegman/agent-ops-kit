"""Run the MCP server: `aok-mcp` or `python -m agent_ops_kit.mcp_server`.

stdio: the client starts this process and talks over stdin and stdout, so
nothing here may print to stdout. Streamable HTTP: the server listens on a
port and many clients can connect.
"""

from __future__ import annotations

import argparse
import sys

from ..service import AokError, build_service
from ..settings import Settings
from ..tracing import setup_tracing
from .server import build_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="aok-mcp", description=__doc__.splitlines()[0])
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", help="HTTP host. Default: AOK_HTTP_HOST")
    parser.add_argument("--port", type=int, help="HTTP port. Default: AOK_HTTP_PORT")
    args = parser.parse_args()

    settings = Settings()
    setup_tracing(settings.otel)
    try:
        server = build_server(build_service(settings), settings.confirm_via, settings.tool_docs)
    except AokError as exc:
        print(f"aok-mcp: {exc.reason}", file=sys.stderr)
        raise SystemExit(2) from None

    if args.transport == "stdio":
        server.run()
    else:
        server.run(
            transport="streamable-http",
            host=args.host or settings.http_host,
            port=args.port or settings.http_port,
        )


if __name__ == "__main__":
    main()
