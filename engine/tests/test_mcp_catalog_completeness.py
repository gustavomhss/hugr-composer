"""Every catalog promise must resolve through the registered MCP surface."""

from __future__ import annotations

import asyncio
import gc
import json
import weakref
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP

from engine.index.manifest import CATALOG_PATH
from mcp_tools.discovery import (
    ALWAYS_VISIBLE_TOOL_NAMES,
    discover_and_register,
    reset_active_bundles,
)


@pytest.fixture
def registered_mcp() -> Iterator[FastMCP]:
    reset_active_bundles()
    app = FastMCP("Composer catalog contract")
    discover_and_register(app)
    yield app
    reset_active_bundles()


def _catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


async def test_every_catalog_name_has_a_registered_endpoint(registered_mcp: FastMCP) -> None:
    catalog = _catalog()
    registered = {tool.name for tool in await registered_mcp.list_tools(run_middleware=False)}
    missing = {
        tool["name"]: tool["module_path"]
        for tool in catalog["tools"]
        if tool["name"] not in registered
    }

    assert not missing, f"Catalog entries have no callable MCP endpoint: {missing}"
    assert registered >= ALWAYS_VISIBLE_TOOL_NAMES


@pytest.mark.parametrize("client_mode", ["auto", "legacy"])
async def test_bundle_activation_exposes_the_complete_canonical_surface(
    registered_mcp: FastMCP, client_mode: str
) -> None:
    catalog = _catalog()
    active: set[str] = set()
    bundles = sorted({tool["bundle"] for tool in catalog["tools"]})
    async with Client(registered_mcp, mode=client_mode) as client:
        initial = {tool.name for tool in await client.list_tools()}
        assert initial == ALWAYS_VISIBLE_TOOL_NAMES
        for bundle in bundles:
            await client.call_tool("fastapi_meta_activate_bundle", {"bundle_name": bundle})
            active.add(bundle)
            expected = ALWAYS_VISIBLE_TOOL_NAMES | {
                tool["name"] for tool in catalog["tools"] if tool["bundle"] in active
            }
            actual = {tool.name for tool in await client.list_tools()}
            assert actual == expected, (
                f"After activating {bundle}: missing={sorted(expected - actual)}, "
                f"unexpected={sorted(actual - expected)}"
            )


@pytest.mark.parametrize("client_mode", ["auto", "legacy"])
async def test_bundle_activation_is_isolated_between_client_sessions(
    registered_mcp: FastMCP, client_mode: str
) -> None:
    catalog = _catalog()
    auth_names = ALWAYS_VISIBLE_TOOL_NAMES | {
        tool["name"] for tool in catalog["tools"] if tool["bundle"] == "auth_access"
    }
    data_names = ALWAYS_VISIBLE_TOOL_NAMES | {
        tool["name"] for tool in catalog["tools"] if tool["bundle"] == "crud_data"
    }
    async with (
        Client(registered_mcp, mode=client_mode) as first,
        Client(registered_mcp, mode=client_mode) as second,
    ):
        await first.call_tool("fastapi_meta_activate_bundle", {"bundle_name": "auth_access"})
        assert {tool.name for tool in await first.list_tools()} == auth_names
        assert {tool.name for tool in await second.list_tools()} == ALWAYS_VISIBLE_TOOL_NAMES

        await second.call_tool("fastapi_meta_activate_bundle", {"bundle_name": "crud_data"})
        assert {tool.name for tool in await second.list_tools()} == data_names
        assert {tool.name for tool in await first.list_tools()} == auth_names

    async with Client(registered_mcp, mode=client_mode) as fresh:
        assert {tool.name for tool in await fresh.list_tools()} == ALWAYS_VISIBLE_TOOL_NAMES


@pytest.mark.parametrize("client_mode", ["auto", "legacy"])
async def test_concurrent_activations_preserve_every_bundle(
    registered_mcp: FastMCP, client_mode: str
) -> None:
    catalog = _catalog()
    bundles = {tool["bundle"] for tool in catalog["tools"]}
    expected = ALWAYS_VISIBLE_TOOL_NAMES | {tool["name"] for tool in catalog["tools"]}
    async with Client(registered_mcp, mode=client_mode) as client:
        await asyncio.gather(
            *(
                client.call_tool("fastapi_meta_activate_bundle", {"bundle_name": bundle})
                for bundle in bundles
            )
        )
        assert {tool.name for tool in await client.list_tools()} == expected


async def test_stateless_http_rejects_activation_without_claiming_success(
    registered_mcp: FastMCP,
) -> None:
    import httpx2
    from fastmcp.client.transports import StreamableHttpTransport

    asgi_app = registered_mcp.http_app(
        path="/mcp", stateless_http=True, allowed_hosts=["testserver"]
    )

    def client_factory(**kwargs) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=asgi_app), trust_env=False, **kwargs
        )

    transport = StreamableHttpTransport(
        "http://testserver/mcp", httpx_client_factory=client_factory
    )
    async with asgi_app.router.lifespan_context(asgi_app), Client(transport) as client:
        result = await client.call_tool(
            "fastapi_meta_activate_bundle", {"bundle_name": "auth_access"}
        )
        assert result.data["ok"] is False
        assert result.data["code"] == "backend-unavailable"
        assert result.data["result"]["activated_bundles"] == []
        assert {tool.name for tool in await client.list_tools()} == ALWAYS_VISIBLE_TOOL_NAMES


async def test_closed_client_state_does_not_keep_its_transport_alive(
    registered_mcp: FastMCP,
) -> None:
    # This lifecycle test deliberately observes the compatibility adapter's
    # weak keys: reconnect isolation alone would not detect retained transports.
    from mcp_tools.discovery import _STREAM_ACTIVE_BUNDLES

    existing = set(_STREAM_ACTIVE_BUNDLES)
    client = Client(registered_mcp)
    async with client:
        await client.call_tool("fastapi_meta_activate_bundle", {"bundle_name": "auth_access"})
        references = [
            weakref.ref(carrier) for carrier in _STREAM_ACTIVE_BUNDLES if carrier not in existing
        ]
        assert len(references) == 1
    del client
    await asyncio.sleep(0)
    gc.collect()

    assert all(reference() is None for reference in references)


async def test_legacy_aliases_preserve_schemas_and_generated_output(
    registered_mcp: FastMCP, tmp_path: Path
) -> None:
    aliases = [tool for tool in _catalog()["tools"] if tool.get("legacy_name")]
    assert aliases, "Fixture must exercise the catalog's legacy generator registrations"
    for metadata in aliases:
        canonical = await registered_mcp.get_tool(metadata["name"])
        legacy = await registered_mcp.get_tool(metadata["legacy_name"])
        assert canonical is not None, metadata["name"]
        assert legacy is not None, metadata["legacy_name"]
        assert canonical.parameters == legacy.parameters

    # Exercise a real generator through both names without any external service.
    metadata = next(tool for tool in aliases if tool["legacy_name"] == "fastapi_semver_generate")
    outputs = [tmp_path / "canonical", tmp_path / "legacy"]
    async with Client(registered_mcp) as client:
        for name, directory in zip(
            (metadata["name"], metadata["legacy_name"]), outputs, strict=True
        ):
            directory.mkdir()
            await client.call_tool(
                name,
                {
                    "output_dir": str(directory),
                    "project_name": "fixture",
                    "initial_version": "2.3.4",
                },
            )
    snapshots = [
        {
            str(path.relative_to(directory)): path.read_bytes()
            for path in directory.rglob("*")
            if path.is_file()
        }
        for directory in outputs
    ]
    assert snapshots[0] == snapshots[1]
    assert snapshots[0]["VERSION"] == b"2.3.4\n"
    assert "scripts/bump_version.py" in snapshots[0]
