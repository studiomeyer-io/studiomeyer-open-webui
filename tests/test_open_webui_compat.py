"""Optional checks against the actual Open WebUI v0.14.3 source.

The source files are downloaded into ignored paths using the commands in README.
Only loader and schema functions are executed, with database/sandbox/dependency
setup replaced locally. No Open WebUI instance or database is started.
"""

import ast
import asyncio
import copy
import inspect
import logging
import os
import re
import sys
import tempfile
import types
import uuid
from pathlib import Path
from typing import Any, Callable, get_type_hints

import pytest
from pydantic import BaseModel, Field, create_model


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SOURCE = ROOT / ".owui-plugin-source.py"
TOOLS_SOURCE = ROOT / ".owui-tools-source.py"
FILES = sorted((ROOT / "functions").glob("*.py")) + sorted((ROOT / "tools").glob("*.py"))


def execute_upstream(path, names, namespace):
    tree = ast.parse(path.read_text())
    selected = [
        node for node in tree.body
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
        ) or (
            isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id in names for target in node.targets)
        )
    ]
    assert len(selected) == len(names)
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)


@pytest.fixture
def upstream(monkeypatch):
    if not PLUGIN_SOURCE.exists() or not TOOLS_SOURCE.exists():
        pytest.skip("Optional upstream sources are absent (see README).")

    tool_module = types.ModuleType("open_webui.utils.tools")
    tool_module.__dict__.update(
        re=re, inspect=inspect, copy=copy, Any=Any, Callable=Callable,
        get_type_hints=get_type_hints, BaseModel=BaseModel, Field=Field, create_model=create_model,
    )
    execute_upstream(TOOLS_SOURCE, {
        "parse_description", "parse_docstring", "convert_function_to_pydantic_model",
        "_resolve_schema_ref", "_dereference_schema_refs", "convert_pydantic_model_to_openai_function_spec",
        "clean_properties", "clean_openai_tool_schema", "get_functions_from_tool", "get_tool_specs",
    }, tool_module.__dict__)
    monkeypatch.setitem(sys.modules, tool_module.__name__, tool_module)

    async def no_sandbox():
        return None

    def no_requirements(requirements):
        assert requirements == ""

    def local_tempfile(**kwargs):
        return tempfile.NamedTemporaryFile(dir=ROOT, **kwargs)

    def rejected(status, message):
        return RuntimeError(f"{status}: {message}")

    loader = dict(
        re=re, ast=ast, inspect=inspect, Callable=Callable, asyncio=asyncio,
        log=logging.getLogger("test.open_webui"), HTTPException=rejected,
        ENABLE_TOOLS=True, ENABLE_FUNCTIONS=True, get_tool_sandbox_engine=no_sandbox,
        install_frontmatter_requirements=no_requirements, types=types, uuid=uuid,
        sys=sys, tempfile=types.SimpleNamespace(NamedTemporaryFile=local_tempfile), os=os,
    )
    execute_upstream(PLUGIN_SOURCE, {
        "extract_frontmatter", "FUNCTION_HOOKS", "upgrade_source", "require_async_methods",
        "load_tool_module_by_id", "load_function_module_by_id",
    }, loader)
    return loader, tool_module


@pytest.mark.parametrize("file", FILES, ids=lambda path: path.name)
def test_real_loader_and_tool_schema(upstream, file):
    loader, tool_module = upstream
    source = file.read_text()
    assert loader["upgrade_source"](source) == source
    metadata = loader["extract_frontmatter"](source)
    assert metadata["version"] == "0.1.0"
    if file.parent.name == "functions":
        plugin, kind, extracted, _ = asyncio.run(
            loader["load_function_module_by_id"]("compat_test", source)
        )
        assert kind == "filter"
        assert inspect.iscoroutinefunction(plugin.inlet)
    else:
        plugin, extracted, _ = asyncio.run(loader["load_tool_module_by_id"]("compat_test", source))
        specs = tool_module.get_tool_specs(plugin)
        expected = 8 if "rag" in file.name else 5
        assert len(specs) == expected
        for spec in specs:
            assert spec["description"]
            assert ":param" not in spec["description"]
            assert "Args:" not in spec["description"]
            for parameter in spec["parameters"]["properties"].values():
                assert parameter["description"]
            assert "api_key" not in spec["parameters"]["properties"]
    assert extracted == metadata
    assert plugin.valves.model_json_schema()["properties"]["api_key"]["input"]["type"] == "password"
