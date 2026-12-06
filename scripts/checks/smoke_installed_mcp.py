"""Exercise an installed Composer executable over MCP stdio, outside its checkout.

Run with the freshly installed environment's Python, not the source test venv.
Only the installed bundle locator is imported; product calls cross real pipes.
No model, Docker daemon, database, credentials, or external service is used.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
from importlib.metadata import distribution, version
from pathlib import Path
from typing import Any

import anyio
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, get_default_environment, stdio_client
from mcp_types import PaginatedRequestParams
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

REQUIRED_TOOLS = {
    "fastapi_meta_home",
    "fastapi_meta_search",
    "fastapi_meta_describe",
    "fastapi_meta_scaffold",
    "fastapi_meta_compose",
    "fastapi_meta_audit",
    "fastapi_meta_verify",
    "fastapi_meta_list_bundle",
    "fastapi_meta_activate_bundle",
    "fastapi_meta_search_primitive",
    "fastapi_meta_search_composition",
    "fastapi_auth",
    "fastapi_data",
    "fastapi_api",
    "fastapi_realtime",
    "fastapi_resiliency",
    "fastapi_observability",
    "fastapi_compliance",
    "fastapi_deployment",
    "fastapi_testing",
}

GENERATED_FILES = {
    "Dockerfile",
    ".dockerignore",
    "docker-compose.prod.yml",
    "scripts/docker-entrypoint.sh",
    "tests/test_add_docker_production_emitted.py",
}


def require(condition: object, message: str) -> None:
    """Keep smoke assertions active even when Python is run with optimization."""
    if not condition:
        raise RuntimeError(message)


def installed_location(checkout: Path) -> Path:
    require(not os.environ.get("PYTHONPATH"), "Run this smoke with PYTHONPATH unset")
    require(sys.prefix != sys.base_prefix, "Use a fresh virtual environment")
    dist = distribution("hugr-composer")
    direct_url = json.loads(dist.read_text("direct_url.json") or "{}")
    require(not direct_url.get("dir_info", {}).get("editable"), "Editable installs are not proof")
    wrapper = Path(dist.locate_file("hugr_composer/__init__.py")).resolve()
    require(wrapper.is_file(), f"Installed bundle locator is missing: {wrapper}")
    require(wrapper.is_relative_to(Path(sys.prefix).resolve()), "Locator is outside the test venv")
    require(not wrapper.is_relative_to(checkout), "Installed locator resolves inside the checkout")
    from hugr_composer import kit_root

    location = kit_root().resolve()
    require(location.is_relative_to(wrapper.parent), "Wheel fell back to an external source tree")
    require((location / "mcp_tools/cli.py").is_file(), "Bundled MCP CLI is missing")
    require(not location.is_relative_to(checkout), "Installed kit resolves inside the checkout")
    return location


async def call(session: ClientSession, name: str, arguments: dict | None = None) -> Any:
    response = await session.call_tool(name, arguments or {}, read_timeout_seconds=30.0)
    return tool_payload(response, name)


def tool_payload(response: Any, name: str) -> Any:
    require(not response.is_error, f"{name} returned an MCP error: {response.content}")
    if response.structured_content is not None:
        return response.structured_content
    texts = [block.text for block in response.content if block.type == "text"]
    require(len(texts) == 1, f"{name} returned no unambiguous JSON content")
    return json.loads(texts[0])


def installed_catalog(kit: Path) -> tuple[dict[str, str], list[str]]:
    catalog = json.loads((kit / "engine/index/catalog.json").read_text(encoding="utf-8"))
    tool_bundles = {tool["name"]: tool["bundle"] for tool in catalog["tools"]}
    require(len(tool_bundles) == len(catalog["tools"]), "Catalog contains duplicate tool names")
    bundles = {
        bundle["name"] for skill in catalog.get("skills", []) for bundle in skill.get("bundles", [])
    }
    require(bundles, "Installed catalog contains no activatable bundles")
    require(set(tool_bundles.values()) <= bundles, "Catalog tools reference undeclared bundles")
    return tool_bundles, sorted(bundles)


def envelope(payload: Any, name: str) -> dict:
    require(isinstance(payload, dict), f"{name} returned a non-object result")
    require(payload.get("ok") is True, f"{name} failed: {payload}")
    require(isinstance(payload.get("result"), dict), f"{name} omitted its result object")
    return payload["result"]


def verify_generated_files(project: Path) -> dict[str, bytes]:
    missing = sorted(name for name in GENERATED_FILES if not (project / name).is_file())
    require(not missing, f"Template-backed generation omitted files: {missing}")
    dockerfile = (project / "Dockerfile").read_text(encoding="utf-8")
    require("FROM " in dockerfile and "HEALTHCHECK" in dockerfile, "Dockerfile is incomplete")
    require("USER " in dockerfile, "Dockerfile omitted its runtime user")
    require(".venv" in (project / ".dockerignore").read_text(), "Hidden template was not rendered")
    require(
        "services:" in (project / "docker-compose.prod.yml").read_text(),
        "Compose services were not rendered",
    )
    for source in project.rglob("*.py"):
        ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    return {
        str(path.relative_to(project)): path.read_bytes()
        for path in project.rglob("*")
        if path.is_file()
    }


async def verify_all_bundles(session: ClientSession, kit: Path) -> dict:
    """Catch tools silently skipped during imports, using the installed catalog."""
    tool_bundles, bundles = installed_catalog(kit)
    canonical = set(tool_bundles)
    for bundle in bundles:
        envelope(
            await call(session, "fastapi_meta_activate_bundle", {"bundle_name": bundle}),
            f"activate bundle {bundle}",
        )

    names: set[str] = set()
    seen_cursors: set[str] = set()
    cursor = None
    while True:
        params = PaginatedRequestParams(cursor=cursor) if cursor is not None else None
        listing = await session.list_tools(params=params)
        names.update(tool.name for tool in listing.tools)
        cursor = listing.next_cursor
        if cursor is None:
            break
        require(cursor not in seen_cursors, "tools/list repeated a pagination cursor")
        seen_cursors.add(cursor)

    expected = canonical | REQUIRED_TOOLS
    missing = sorted(expected - names)
    require(
        not missing,
        f"After activating every bundle, tools/list omitted {len(missing)} canonical/required "
        f"tools ({len(names)} visible, {len(expected)} required): {missing}",
    )
    return {
        "all_bundle_tool_count": len(names),
        "canonical_tools_verified": len(canonical),
        "expected_all_bundle_tool_count": len(expected),
    }


@contextlib.asynccontextmanager
async def modern_client(command: Path, work: Path, message_handler: Any):
    """Own one child process, with bounded cleanup even after cancellation."""
    transport = StdioTransport(
        command=str(command),
        args=[],
        cwd=str(work),
        env={"PYTHONNOUSERSITE": "1"},
        keep_alive=False,
    )
    client = Client(
        transport,
        timeout=30.0,
        init_timeout=30.0,
        cache=False,
        message_handler=message_handler,
    )
    try:
        async with client:
            require(
                client.protocol_version in MODERN_PROTOCOL_VERSIONS,
                f"FastMCP's modern stdio check negotiated {client.protocol_version!r}",
            )
            yield client
    finally:
        # FastMCP owns a background transport task. Close it explicitly under a
        # shield; its SDK stdio transport bounds stdin/TERM/KILL cleanup itself.
        with anyio.fail_after(15, shield=True):
            await client.close()


async def modern_names(client: Client) -> set[str]:
    """Fetch actual responses, never a previously cached tool listing."""
    names: set[str] = set()
    cursors: set[str] = set()
    cursor = None
    while True:
        result = await client.list_tools_mcp(cursor=cursor, cache_mode="bypass")
        names.update(tool.name for tool in result.tools)
        cursor = result.next_cursor
        if cursor is None:
            return names
        require(cursor not in cursors, "Modern tools/list repeated a pagination cursor")
        cursors.add(cursor)


async def modern_activate(client: Client, bundle: str) -> None:
    name = "fastapi_meta_activate_bundle"
    result = await client.call_tool_mcp(name, {"bundle_name": bundle}, timeout=30.0)
    envelope(tool_payload(result, name), f"modern activation of {bundle}")


def bundle_surface(tool_bundles: dict[str, str], active: set[str]) -> set[str]:
    return REQUIRED_TOOLS | {name for name, bundle in tool_bundles.items() if bundle in active}


def require_surface(actual: set[str], expected: set[str], stage: str) -> None:
    require(
        actual == expected,
        f"{stage}: missing={sorted(expected - actual)}, unexpected={sorted(actual - expected)}",
    )


async def exercise_modern_stdio(command: Path, kit: Path, work: Path, message_handler: Any) -> dict:
    """Prove modern activation, independent clients and a fresh reconnection."""
    tool_bundles, bundles = installed_catalog(kit)
    require(len(bundles) >= 2, "Isolation check requires two different catalog bundles")
    with anyio.fail_after(120):
        async with (
            modern_client(command, work, message_handler) as first,
            modern_client(command, work, message_handler) as second,
        ):
            protocol = first.protocol_version
            require(second.protocol_version == protocol, "Modern clients negotiated different eras")
            require_surface(await modern_names(first), REQUIRED_TOOLS, "Modern initial surface")
            require_surface(await modern_names(second), REQUIRED_TOOLS, "Second initial surface")

            active = {bundles[0]}
            await modern_activate(first, bundles[0])
            require_surface(
                await modern_names(first), bundle_surface(tool_bundles, active), "First activation"
            )
            require_surface(
                await modern_names(second), REQUIRED_TOOLS, "Activation leaked into second client"
            )
            await modern_activate(second, bundles[1])
            second_expected = bundle_surface(tool_bundles, {bundles[1]})
            require_surface(await modern_names(second), second_expected, "Second activation")
            require_surface(
                await modern_names(first),
                bundle_surface(tool_bundles, active),
                "Second activation leaked into first client",
            )

            for bundle in bundles[1:]:
                await modern_activate(first, bundle)
                active.add(bundle)
                require_surface(
                    await modern_names(first),
                    bundle_surface(tool_bundles, active),
                    f"Modern activation of {bundle}",
                )
            expected = set(tool_bundles) | REQUIRED_TOOLS
            require_surface(await modern_names(first), expected, "Modern complete catalog")
            require_surface(await modern_names(second), second_expected, "Second client isolation")

        async with modern_client(command, work, message_handler) as reconnected:
            require(reconnected.protocol_version == protocol, "Reconnect changed protocol era")
            require_surface(
                await modern_names(reconnected), REQUIRED_TOOLS, "Reconnect retained activation"
            )

    return {
        "protocol_version": protocol,
        "initial_tool_count": len(REQUIRED_TOOLS),
        "all_bundle_tool_count": len(expected),
        "canonical_tools_verified": len(tool_bundles),
        "expected_all_bundle_tool_count": len(expected),
        "independent_clients_verified": True,
        "reconnected_tool_count": len(REQUIRED_TOOLS),
    }


async def exercise(session: ClientSession, project: Path, kit: Path) -> dict:
    initialized = await session.initialize()
    listing = await session.list_tools()
    require(listing.next_cursor is None, "Default tool surface unexpectedly requires pagination")
    names = {tool.name for tool in listing.tools}
    require(not REQUIRED_TOOLS - names, f"Missing MCP tools: {sorted(REQUIRED_TOOLS - names)}")
    require(
        len(names) <= 30, f"Default MCP surface exceeded its existing 30-tool cap: {len(names)}"
    )

    home = envelope(await call(session, "fastapi_meta_home"), "home")
    require(home.get("landscape"), "Home returned an empty catalog")
    require(home.get("counts", {}).get("tools_total", 0) > 0, "Catalog has no tools")
    search = envelope(
        await call(session, "fastapi_meta_search", {"query": "docker production", "k": 5}),
        "search",
    )
    hits = search.get("hits", [])
    require(hits, "Catalog search returned no results")
    described = envelope(
        await call(session, "fastapi_meta_describe", {"name": hits[0]["name"]}), "describe"
    )
    require(described.get("kind") in {"tool", "primitive", "recipe"}, "Description has no kind")

    # This path reads the YAML registry and primitive bodies, independently of
    # the prebuilt home/search catalog. FastMCP wraps list returns in `result`.
    primitives = await call(
        session, "fastapi_meta_search_primitive", {"query": "PasswordHasher", "limit": 3}
    )
    if isinstance(primitives, dict):
        primitives = primitives.get("result")
    require(isinstance(primitives, list) and primitives, "Primitive retrieval returned no hits")
    require(any(hit.get("name") == "PasswordHasher" for hit in primitives), "Wrong primitive hits")

    tree = envelope(await call(session, "fastapi_deployment", {"action": "list"}), "tree")
    require(tree.get("domain") == "deployment", "Wrong domain dispatcher")
    arguments = {"action": "add_docker_production", "params": {"output_dir": str(project)}}
    generated = envelope(await call(session, "fastapi_deployment", arguments), "generation")
    before = verify_generated_files(project)
    require(generated, "Generation returned no result")

    # Replaying the same slice must not rewrite user files or claim new output.
    envelope(await call(session, "fastapi_deployment", arguments), "idempotent replay")
    after = verify_generated_files(project)
    require(before == after, "Replaying the Docker slice changed generated files")
    full_catalog = await verify_all_bundles(session, kit)
    return {
        "protocol_version": initialized.protocol_version,
        "server": initialized.server_info.name,
        "visible_tool_count": len(names),
        "required_tools": sorted(REQUIRED_TOOLS),
        "catalog_counts": home["counts"],
        "search_hits": [hit["name"] for hit in hits],
        "primitive_hits": [hit["name"] for hit in primitives],
        "generated_files": sorted(before),
        "idempotent_replay": True,
        **full_catalog,
    }


async def smoke(command: Path, kit: Path) -> dict:
    protocol_errors: list[str] = []

    async def capture_protocol_error(message: Any) -> None:
        if isinstance(message, Exception):
            protocol_errors.append(str(message))

    with tempfile.TemporaryDirectory(prefix="hugr-installed-mcp-") as directory:
        work = Path(directory)
        project = work / "generated-project"
        project.mkdir()
        params = StdioServerParameters(
            command=str(command), cwd=work, env={"PYTHONNOUSERSITE": "1"}
        )
        # The SDK inherits only safe environment names (not PYTHONPATH or API
        # keys), owns the child process group, and bounds EOF/TERM/KILL cleanup.
        # Keep the timeout outside both async contexts so cancellation unwinds
        # the session before the transport's shielded process cleanup.
        with anyio.fail_after(120):
            async with (
                stdio_client(params) as (reader, writer),
                ClientSession(
                    reader,
                    writer,
                    read_timeout_seconds=30.0,
                    message_handler=capture_protocol_error,
                ) as session,
            ):
                result = await exercise(session, project, kit)
        result["modern_stdio"] = await exercise_modern_stdio(
            command, kit, work, capture_protocol_error
        )
        require(
            not protocol_errors, f"Server emitted invalid stdout protocol data: {protocol_errors}"
        )
        return result


def expect_startup_failure(command: Path, checkout: Path, message: str) -> None:
    """A corrupt installed CLI must fail even when started beside source code."""
    with subprocess.Popen(
        [str(command)],
        cwd=checkout,
        env=get_default_environment() | {"PYTHONNOUSERSITE": "1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(input="", timeout=10)
        finally:
            if process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
    require(process.returncode != 0, "Corrupt installed CLI silently fell back to the checkout")
    require(not stdout.strip(), "Corrupt CLI emitted stdout protocol data before failing")
    require(message in stderr, f"CLI failed for an unexpected reason: {stderr[-2000:]}")


def check_bundle_failures(command: Path, checkout: Path, kit: Path) -> list[str]:
    """Temporarily damage only the disposable venv; restore it on every exit."""
    checked = []
    for path, message in (
        (kit, "Composer's installed kit is missing"),
        (kit / "VERSION", "Composer kit is incomplete"),
    ):
        backup = path.with_name(path.name + ".install-smoke-hidden")
        require(not backup.exists(), f"Refusing to overwrite smoke backup: {backup}")
        path.rename(backup)
        try:
            expect_startup_failure(command, checkout, message)
        finally:
            backup.rename(path)
        checked.append(message)
    return checked


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--command", type=Path, required=True)
    parser.add_argument(
        "--check-bundle-failures",
        action="store_true",
        help="Also test absent/incomplete bundles; use only with a disposable Linux venv",
    )
    args = parser.parse_args()
    location = installed_location(args.checkout.resolve())
    command = args.command.resolve()
    require(command.is_file() and os.access(command, os.X_OK), f"Invalid entrypoint: {command}")
    require(command.is_relative_to(Path(sys.prefix).resolve()), "Entrypoint is outside the venv")
    result = anyio.run(smoke, command, location)
    if args.check_bundle_failures:
        result["bundle_failure_checks"] = check_bundle_failures(
            command, args.checkout.resolve(), location
        )
    result.update(
        installed_kit=str(location),
        composer_version=version("hugr-composer"),
        fastmcp_version=version("fastmcp"),
        mcp_version=version("mcp"),
    )
    sys.stdout.write(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
