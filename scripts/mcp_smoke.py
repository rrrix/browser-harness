"""Drive a browser-use MCP server exactly as Claude Code has it registered.

Usage: mcp_smoke.py SERVER_NAME SCREENSHOT_PATH

Run it with the Python of the installed browser-use tool, which has the mcp package.
"""

import asyncio
import base64
import json
import os
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CODE = """
new_tab('https://example.com')
wait_for_load()
print('TITLE', js('document.title'))
print('AGENT', cdp('Browser.getVersion')['product'])
"""


def registered_server(name: str) -> StdioServerParameters:
    config = Path.home() / ".claude.json"
    servers = json.loads(config.read_text()).get("mcpServers", {})
    if name not in servers:
        raise SystemExit(
            f"{name} is not registered at user scope in {config}; found {sorted(servers)}"
        )
    entry = servers[name]
    return StdioServerParameters(
        command=entry["command"],
        args=entry.get("args", []),
        env={**os.environ, **entry.get("env", {})},
    )


def remote_connections() -> list[str]:
    """Non-loopback TCP connections held by the server or daemon.

    The browser is left out: it matches the process pattern through its profile path, and loading a page is remote.
    """
    pids = subprocess.run(
        ["pgrep", "-f", "browser_use|browser_harness|browser-use"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    pids = [pid for pid in pids if int(pid) != os.getpid()]
    if not pids:
        raise SystemExit(
            "no browser-use process found while the server should be running"
        )
    out = subprocess.run(
        ["lsof", "-nP", "-a", "-iTCP", "-sTCP:ESTABLISHED", "-p", ",".join(pids)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    browsers = ("Chromium", "Helium")
    return [
        line
        for line in out.splitlines()[1:]
        if not line.startswith(browsers)
        and "->127.0.0.1:" not in line
        and "->[::1]:" not in line
    ]


async def main(name: str, screenshot: Path) -> int:
    failures = []
    async with (
        stdio_client(registered_server(name)) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        print("tools:", sorted(t.name for t in (await session.list_tools()).tools))

        result = await session.call_tool("browser_exec", {"code": CODE})
        text = "\n".join(block.text for block in result.content if block.type == "text")
        print(text)
        if "Example Domain" not in text:
            failures.append("page title was not read")

        shot = await session.call_tool("browser_screenshot", {"max_dim": 1200})
        images = [block for block in shot.content if block.type == "image"]
        if images:
            screenshot.write_bytes(base64.b64decode(images[0].data))
            print("screenshot:", screenshot, screenshot.stat().st_size, "bytes")
        else:
            failures.append(f"no screenshot: {shot.content}")

        await session.call_tool("browser_exec", {"code": "release_tabs()"})

        if remote := remote_connections():
            failures.append("non-loopback connections:\n" + "\n".join(remote))
        else:
            print("connections: loopback only")

    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1], Path(sys.argv[2]))))
