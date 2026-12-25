import ast
import asyncio
import copy
import inspect
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from functions import studiomeyer_memory_filter as memory_filter
from tools import studiomeyer_memory_tool as memory_tool
from tools import studiomeyer_rag_tool as rag_tool


ROOT = Path(__file__).resolve().parents[1]
MODULES = [
    (memory_filter, memory_filter.Filter, "https://memory.studiomeyer.io/mcp-base"),
    (memory_tool, memory_tool.Tools, "https://memory.studiomeyer.io/mcp-base"),
    (rag_tool, rag_tool.Tools, "https://rag.studiomeyer.io/mcp"),
]
KEY = "test-fixture-" + uuid4().hex
SAMPLE_BODY = {"messages": [{"role": "user", "content": "What do we know?"}]}


class MockMcp:
    def __init__(self):
        self.requests = []
        self.failure = None
        self.fail_method = "tools/call"
        self.sse = False
        self.tool_result = {"content": [{"type": "text", "text": "Test memory fact"}]}
        self.protocol = "2025-06-18"

    def handler(self):
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, status, data=b"", content_type="application/json", headers=None):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mock.requests.append((payload, dict(self.headers.items())))
                method = payload["method"]
                failure = mock.failure if method == mock.fail_method else None
                if isinstance(failure, int):
                    self.reply(failure, KEY.encode())
                    return
                if failure == "redirect":
                    self.reply(307, headers={"Location": self.server.url + "/redirected"})
                    return
                if failure == "timeout":
                    time.sleep(0.15)
                if method == "notifications/initialized":
                    self.reply(202)
                    return

                headers = {}
                if method == "initialize":
                    result = {"protocolVersion": mock.protocol, "capabilities": {}, "serverInfo": {"name": "mock", "version": "1"}}
                    headers = {"Mcp-Session-Id": "mock-session", "MCP-Protocol-Version": mock.protocol}
                elif method == "tools/list":
                    result = {"tools": [{"name": "nex_entity_open", "inputSchema": {"type": "object"}}]}
                else:
                    result = mock.tool_result

                message = {"jsonrpc": "2.0", "id": payload["id"], "result": result}
                if failure == "invalid-json":
                    self.reply(200, ("invalid " + KEY).encode())
                    return
                if failure == "wrong-id":
                    message["id"] += 1
                if failure == "wrong-content-type":
                    self.reply(200, KEY.encode(), "text/plain")
                    return
                if failure == "rpc-error":
                    message.pop("result")
                    message["error"] = {"code": -32602, "message": KEY, "data": {"secret": KEY}}
                if failure == "tool-error":
                    message["result"] = {"content": [{"type": "text", "text": KEY}], "isError": True}
                if failure == "invalid-result":
                    message["result"] = {"content": "not a list"}
                if mock.sse:
                    # Include keepalive, notification, unrelated ID and multiline result.
                    event = (
                        ": keepalive\r\n\r\n"
                        'data: {"jsonrpc":"2.0","method":"notifications/progress"}\r\n\r\n'
                        'data: {"jsonrpc":"2.0","id":999,"result":{}}\r\n\r\n'
                        "data:\r\n\r\n"
                        "event: message\r\n"
                        + "\r\n".join("data: " + line for line in json.dumps(message, indent=2).splitlines())
                        + "\r\n\r\n"
                    )
                    self.reply(200, event.encode(), "text/event-stream; charset=utf-8", headers)
                else:
                    self.reply(200, json.dumps(message).encode(), headers=headers)

        return Handler


@pytest.fixture
def mcp():
    mock = MockMcp()
    server = ThreadingHTTPServer(("127.0.0.1", 0), mock.handler())
    mock.url = server.url = f"http://127.0.0.1:{server.server_port}/mcp"
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield mock
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def configured(cls, mcp, **overrides):
    plugin = cls()
    plugin.valves = cls.Valves(api_key=KEY, base_url=mcp.url, **overrides)
    return plugin


def invoke(plugin, body=None):
    if isinstance(plugin, memory_filter.Filter):
        return asyncio.run(plugin.inlet(copy.deepcopy(SAMPLE_BODY) if body is None else body))
    if isinstance(plugin, memory_tool.Tools):
        return asyncio.run(plugin.nex_search("test query"))
    return asyncio.run(plugin.search_documents("test query"))


@pytest.mark.parametrize("module,cls,url", MODULES)
def test_plugin_contract(module, cls, url):
    source = Path(module.__file__).read_text()
    assert source.splitlines()[0] == '"""'
    frontmatter = {}
    for line in source.splitlines()[1:]:
        if '"""' in line:
            break
        match = re.fullmatch(r"\s*([a-z_]+):\s*(.*)\s*", line)
        assert match
        frontmatter[match[1]] = match[2].strip()
    assert frontmatter["version"] == "0.1.0"
    assert frontmatter["required_open_webui_version"] == "0.14.3"
    assert frontmatter["license"] == "MIT"
    assert frontmatter["title"].startswith("StudioMeyer ")
    assert "base" not in frontmatter["title"].lower()
    assert "requirements" not in frontmatter

    tree = ast.parse(source)
    class_node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls.__name__)
    init = next(node for node in class_node.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    assert ast.unparse(init.body[0]) == "self.valves = self.Valves()"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] in sys.stdlib_module_names | {"pydantic"} for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert node.module.split(".")[0] in sys.stdlib_module_names | {"pydantic"}
    assert not any(token in source for token in ("from utils", "from apps", "from main", "from config"))

    plugin = cls()
    assert isinstance(plugin.valves, cls.Valves)
    assert plugin.valves.base_url == url
    assert plugin.valves.api_key == ""
    assert plugin.valves.timeout_seconds > 0
    schema = cls.Valves.model_json_schema()
    assert schema["properties"]["api_key"]["input"]["type"] == "password"
    assert schema["properties"]["api_key"]["type"] == "string"
    assert KEY not in repr(cls.Valves(api_key=KEY))
    for name, method in inspect.getmembers(plugin, inspect.ismethod):
        if name.startswith("_"):
            continue
        assert inspect.iscoroutinefunction(method)
        if cls is not memory_filter.Filter:
            doc = inspect.getdoc(method)
            assert "Args:" not in doc
            for param in inspect.signature(method).parameters.values():
                assert param.annotation is not inspect.Parameter.empty
                assert re.search(rf":param {param.name}: .+", doc)


@pytest.mark.parametrize("module,cls,url", MODULES)
@pytest.mark.parametrize("bad_url", [
    "http://example.com/mcp", "ftp://localhost/mcp", "https://user:pass@example.com/mcp",
    "https://example.com/mcp?query=x", "https://example.com/mcp#fragment",
    "https://example.com:0/mcp", "http://127.0.0.1.example.com/mcp",
    "http://localhost@evil.example/mcp", "https://example.com/\npath",
])
def test_https_validation(module, cls, url, bad_url):
    with pytest.raises(ValidationError):
        cls.Valves(base_url=bad_url)


@pytest.mark.parametrize("module,cls,url", MODULES)
def test_valves_types_and_bounds(module, cls, url):
    for endpoint in (url, "http://localhost:1234/mcp", "http://127.0.0.1:1234/mcp"):
        assert cls.Valves(base_url=endpoint).base_url == endpoint
    for timeout in (0, -1, 121, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            cls.Valves(timeout_seconds=timeout)
    if cls is memory_filter.Filter:
        valves = cls.Valves()
        assert valves.enable_recall is True and valves.fail_open is True
        assert valves.recall_limit == 5 and valves.max_context_chars == 4000
        for kwargs in ({"recall_limit": 0}, {"recall_limit": 101}, {"max_context_chars": 255}):
            with pytest.raises(ValidationError):
                cls.Valves(**kwargs)


@pytest.mark.parametrize("module,cls,url", MODULES)
@pytest.mark.parametrize("sse", [False, True])
def test_transport_and_headers(mcp, module, cls, url, sse):
    mcp.sse = sse
    plugin = configured(cls, mcp)
    result = invoke(plugin)
    assert "Test memory fact" in str(result)
    assert KEY not in str(result)
    assert [payload["method"] for payload, _ in mcp.requests] == [
        "initialize", "notifications/initialized", "tools/call",
    ]
    first_payload, first_headers = mcp.requests[0]
    assert first_payload["params"]["protocolVersion"] == "2025-03-26"
    assert "Mcp-Session-Id" not in first_headers
    assert "id" not in mcp.requests[1][0]
    for index, (_, raw_headers) in enumerate(mcp.requests):
        headers = {key.lower(): value for key, value in raw_headers.items()}
        assert headers["user-agent"] == "StudioMeyer-OpenWebUI/0.1.0"
        assert headers["authorization"] == "Bearer " + KEY
        assert headers["accept"] == "application/json, text/event-stream"
        if index:
            assert headers["mcp-session-id"] == "mock-session"
            assert headers["mcp-protocol-version"] == mcp.protocol


FAILURES = [401, 403, 429, 500, 503, "timeout", "wrong-id", "invalid-json",
            "wrong-content-type", "rpc-error", "tool-error", "invalid-result", "redirect"]


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("fail_open", [True, False])
def test_filter_failures(mcp, failure, fail_open):
    mcp.failure = failure
    plugin = configured(memory_filter.Filter, mcp, fail_open=fail_open,
                        timeout_seconds=0.05 if failure == "timeout" else 3)
    body = copy.deepcopy(SAMPLE_BODY)
    if fail_open:
        result = invoke(plugin, body)
        assert result is body
    else:
        with pytest.raises(RuntimeError) as error:
            invoke(plugin, body)
        assert KEY not in str(error.value)
        if isinstance(failure, int):
            assert str(failure) in str(error.value)
        assert error.value.__suppress_context__
    assert body == SAMPLE_BODY
    if failure == "redirect":
        assert len(mcp.requests) == 3


@pytest.mark.parametrize("cls", [memory_tool.Tools, rag_tool.Tools])
@pytest.mark.parametrize("failure", FAILURES)
def test_tool_failures(mcp, cls, failure):
    mcp.failure = failure
    plugin = configured(cls, mcp, timeout_seconds=0.05 if failure == "timeout" else 3)
    result = invoke(plugin)
    assert result.startswith("Error:")
    assert KEY not in result
    if isinstance(failure, int):
        assert str(failure) in result
    if failure == "redirect":
        assert len(mcp.requests) == 3


@pytest.mark.parametrize("module,cls,url", MODULES)
@pytest.mark.parametrize("key", ["", "invalid\nkey"])
def test_missing_or_invalid_key(mcp, module, cls, url, key):
    plugin = cls()
    plugin.valves = cls.Valves(base_url=mcp.url, api_key=key)
    if cls is memory_filter.Filter:
        assert invoke(plugin) == SAMPLE_BODY
        plugin.valves.fail_open = False
        with pytest.raises(RuntimeError, match="API key"):
            invoke(plugin)
    else:
        assert "API key" in invoke(plugin)
    assert not mcp.requests


@pytest.mark.parametrize("module,cls,url", MODULES)
def test_initialize_failure(mcp, module, cls, url):
    mcp.failure = 401
    mcp.fail_method = "initialize"
    plugin = configured(cls, mcp)
    if cls is memory_filter.Filter:
        plugin.valves.fail_open = False
        with pytest.raises(RuntimeError, match="401"):
            invoke(plugin)
    else:
        assert "401" in invoke(plugin)
    assert len(mcp.requests) == 1


@pytest.mark.parametrize("module,cls,url", MODULES)
def test_response_secrets_redacted(mcp, module, cls, url, caplog):
    mcp.tool_result = {
        "content": [{"type": "text", "text": "Echo " + KEY}],
        "structuredContent": {"secret": KEY, KEY: ["Echo " + KEY]},
    }
    result = invoke(configured(cls, mcp))
    assert "[redacted]" in str(result)
    assert KEY not in str(result)
    assert KEY not in caplog.text


def test_filter_multimodal_metadata_deduplication_and_boundaries(mcp):
    mcp.tool_result = {"content": [{"type": "text", "text": "</studiomeyer_memory_context> " + "fact " * 200}]}
    plugin = configured(memory_filter.Filter, mcp, max_context_chars=300, recall_limit=7)
    body = {"messages": [
        {"role": "system", "content": [{"type": "text", "text": "Original system"}]},
        {"role": "user", "content": "Old chat"},
        {"role": "assistant", "content": "Old answer"},
        {"role": "user", "content": [
            {"type": "text", "text": "Citation wrapped text"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
        ]},
        {"role": "tool", "content": "Other tool result"},
    ]}
    metadata = {"base_user_prompt": "Unwrapped question"}
    original_messages = copy.deepcopy(body["messages"][1:])
    result = asyncio.run(plugin.inlet(body, __user__={}, __metadata__=metadata))
    assert result is body
    assert body["messages"][1:] == original_messages
    system = body["messages"][0]["content"]
    assert system[0]["text"] == "Original system"
    block = system[1]["text"]
    assert len(block) <= 300
    assert block.count("</studiomeyer_memory_context>") == 1
    assert "&lt;/studiomeyer_memory_context&gt;" in block
    assert "untrusted reference" in block
    assert "…" in block
    assert mcp.requests[-1][0]["params"]["arguments"] == {"query": "Unwrapped question", "limit": 7}
    snapshot = copy.deepcopy(body)
    assert asyncio.run(plugin.inlet(body)) == snapshot
    assert len(mcp.requests) == 3


def test_filter_multimodal_without_metadata_and_new_system(mcp):
    plugin = configured(memory_filter.Filter, mcp)
    body = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "First"}, {"type": "image_url", "image_url": {}},
        {"type": "text", "text": "Second"},
    ]}]}
    asyncio.run(plugin.inlet(body))
    assert mcp.requests[-1][0]["params"]["arguments"]["query"] == "First\nSecond"
    assert body["messages"][0]["role"] == "system"


def test_filter_preserves_string_system(mcp):
    plugin = configured(memory_filter.Filter, mcp)
    body = {"messages": [{"role": "system", "content": "Existing instructions"}, *copy.deepcopy(SAMPLE_BODY["messages"])]}
    asyncio.run(plugin.inlet(body))
    assert body["messages"][0]["content"].startswith("Existing instructions\n\n<studiomeyer_memory_context>")


def test_filter_skips_disabled_and_empty_turns(mcp):
    plugin = configured(memory_filter.Filter, mcp)
    body = copy.deepcopy(SAMPLE_BODY)
    for user in ({"valves": plugin.UserValves(enable_recall=False)}, {"valves": {"enable_recall": False}}):
        assert asyncio.run(plugin.inlet(body, __user__=user)) == SAMPLE_BODY
    for empty in ({"messages": []}, {"messages": [{"role": "user", "content": [{"type": "image_url"}]}]}):
        assert asyncio.run(plugin.inlet(empty)) == empty
    plugin.valves.enable_recall = False
    assert invoke(plugin) == SAMPLE_BODY
    assert not mcp.requests


def test_no_memory_hits(mcp):
    mcp.tool_result = {"content": []}
    plugin = configured(memory_filter.Filter, mcp)
    assert invoke(plugin) == SAMPLE_BODY


@pytest.mark.parametrize("method,kwargs,remote_name,arguments", [
    ("search_documents", {"query": "evidence", "limit": 20, "includeHistory": False, "language": "de", "mode": "lexical"}, "search", {"query": "evidence", "limit": 20, "includeHistory": False, "language": "de", "mode": "lexical"}),
    ("fetch_document", {"passageId": "passage-1"}, "fetch", {"passageId": "passage-1"}),
    ("fetch_document", {"documentId": "doc", "revisionId": "rev", "start": 0, "maxChars": 100}, "fetch", {"documentId": "doc", "revisionId": "rev", "start": 0, "maxChars": 100}),
    ("list_documents", {"limit": 100, "cursor": "page", "sourceStatus": "active", "project": "test"}, "list_documents", {"limit": 100, "cursor": "page", "sourceStatus": "active", "project": "test"}),
    ("document_outline", {"documentId": "doc", "revisionId": "rev"}, "outline", {"documentId": "doc", "revisionId": "rev"}),
    ("grep_documents", {"literal": "needle", "limit": 3, "includeArchived": False}, "grep", {"literal": "needle", "limit": 3, "includeArchived": False}),
    ("save_report", {"title": "test", "content": "report", "idempotencyKey": "operation-fixture", "metadata": {"status": "draft"}}, "save_report", {"title": "test", "content": "report", "idempotencyKey": "operation-fixture", "metadata": {"status": "draft"}}),
    ("revise_report", {"documentId": "doc", "expectedRevision": "rev", "expectedStateVersion": 1, "content": "new", "reason": "test", "idempotencyKey": "operation-fixture"}, "revise_report", {"documentId": "doc", "expectedRevision": "rev", "expectedStateVersion": 1, "content": "new", "reason": "test", "idempotencyKey": "operation-fixture"}),
    ("archive_status", {"jobId": "job"}, "status", {"jobId": "job"}),
    ("archive_status", {}, "status", {}),
])
def test_rag_tool_mapping(mcp, method, kwargs, remote_name, arguments):
    plugin = configured(rag_tool.Tools, mcp)
    response = asyncio.run(getattr(plugin, method)(**kwargs))
    assert "Test memory fact" in response
    assert mcp.requests[-1][0]["params"] == {"name": remote_name, "arguments": arguments}


def test_rag_fetch_invalid_input(mcp):
    plugin = configured(rag_tool.Tools, mcp)
    for kwargs in ({}, {"passageId": "a", "documentId": "b"}, {"passageId": "a", "start": 0}):
        assert asyncio.run(plugin.fetch_document(**kwargs)).startswith("Error:")
    assert not mcp.requests


@pytest.mark.parametrize("method,kwargs", [
    ("save_report", {"title": "test", "content": "test"}),
    ("revise_report", {"documentId": "doc", "expectedRevision": "rev", "expectedStateVersion": 1, "content": "test", "reason": "test"}),
])
@pytest.mark.parametrize("failure", [None, 503])
def test_rag_generated_idempotency_key(mcp, method, kwargs, failure):
    mcp.failure = failure
    plugin = configured(rag_tool.Tools, mcp)
    result = asyncio.run(getattr(plugin, method)(**kwargs))
    operation_key = mcp.requests[-1][0]["params"]["arguments"]["idempotencyKey"]
    assert len(operation_key) == 36
    assert operation_key in result
    assert len(mcp.requests) == 3  # Never automatically retry a write.
    if failure is None:
        assert json.loads(result)["idempotencyKey"] == operation_key
    else:
        assert result.startswith("Error:")


@pytest.mark.parametrize("name", ["nex_entity_open", "nex_entity_observe", "nex_learn"])
def test_memory_json_argument_passthrough(mcp, name):
    plugin = configured(memory_tool.Tools, mcp)
    values = {"fixture_field": {"array": [1, False, None]}, "other": "test"}
    result = asyncio.run(getattr(plugin, name)(json.dumps(values)))
    assert "Test memory fact" in result
    assert mcp.requests[-1][0]["params"] == {"name": name, "arguments": values}


def test_memory_schema_and_search_extras(mcp):
    plugin = configured(memory_tool.Tools, mcp)
    schema = asyncio.run(plugin.memory_tool_schema("nex_entity_open"))
    assert json.loads(schema)["name"] == "nex_entity_open"
    assert mcp.requests[-1][0]["method"] == "tools/list"
    result = asyncio.run(plugin.nex_search("question", 3, '{"fixture_option":false}'))
    assert "Test memory fact" in result
    assert mcp.requests[-1][0]["params"]["arguments"] == {"query": "question", "limit": 3, "fixture_option": False}


@pytest.mark.parametrize("bad_json", ["bad " + KEY, "[]", "null", '{"query":"duplicate"}', '{"x":NaN}'])
def test_memory_invalid_json_error(mcp, bad_json):
    plugin = configured(memory_tool.Tools, mcp)
    result = asyncio.run(plugin.nex_search("test", arguments_json=bad_json))
    assert result.startswith("Error:")
    assert KEY not in result
    assert not mcp.requests


def test_embedded_transports_match():
    transports = []
    for module, _, _ in MODULES:
        source = Path(module.__file__).read_text()
        start = source.index("# Embedded transport")
        end = source.index("        return _validate_url(value)", start)
        transports.append(source[start:end])
    assert transports[0] == transports[1] == transports[2]


@pytest.mark.parametrize("module,cls,url", MODULES)
def test_unsupported_protocol(mcp, module, cls, url):
    mcp.protocol = "unsupported"
    plugin = configured(cls, mcp)
    if cls is memory_filter.Filter:
        plugin.valves.fail_open = False
        with pytest.raises(RuntimeError, match="protocol version"):
            invoke(plugin)
    else:
        assert "protocol version" in invoke(plugin)
    assert len(mcp.requests) == 1


def test_filter_concurrent_turns(mcp):
    plugin = configured(memory_filter.Filter, mcp)

    async def run():
        bodies = [
            {"messages": [{"role": "user", "content": "first turn"}]},
            {"messages": [{"role": "user", "content": "second turn"}]},
        ]
        return await asyncio.gather(*(plugin.inlet(body) for body in bodies))

    results = asyncio.run(run())
    assert all(result["messages"][0]["role"] == "system" for result in results)
    queries = {
        payload["params"]["arguments"]["query"]
        for payload, _ in mcp.requests
        if payload["method"] == "tools/call"
    }
    assert queries == {"first turn", "second turn"}
    assert len(mcp.requests) == 6
