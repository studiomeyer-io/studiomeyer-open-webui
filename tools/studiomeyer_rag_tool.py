"""
title: StudioMeyer RAG Tool
author: StudioMeyer
author_url: https://studiomeyer.io
description: Search, read, save and revise documents in StudioMeyer RAG.
version: 0.1.0
git_url: https://github.com/studiomeyer-io/studiomeyer-open-webui
license: MIT
required_open_webui_version: 0.14.3
"""

import asyncio
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


# Embedded transport: each plugin is independently installable in Open WebUI.
_USER_AGENT = "StudioMeyer-OpenWebUI/0.1.0"
_PROTOCOL_VERSION = "2025-03-26"
_SUPPORTED_VERSIONS = {_PROTOCOL_VERSION, "2025-06-18", "2025-11-25"}
_MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class _McpError(Exception):
    """An error with locally generated, credential-safe text."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlsplit(url)
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "?" in url
            or "#" in url
            or "\\" in url
            or any(ord(char) <= 32 or ord(char) >= 127 for char in url)
            or parsed.port == 0
        ):
            raise ValueError
        if parsed.scheme == "https" or (
            parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
        ):
            return url
    except (ValueError, TypeError):
        pass
    raise ValueError("Use HTTPS, or HTTP to localhost/127.0.0.1 for testing.")


def _redact(text: str, api_key: str) -> str:
    return text.replace(api_key, "[redacted]") if api_key else text


def _safe_json(value: object, api_key: str) -> str:
    # Mask bearer tokens across the serialized response, including property names.
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return _redact(text, api_key)


def _http_error(status: int) -> _McpError:
    messages = {
        401: "Invalid or missing API key. Check the plugin Valves.",
        403: "Access denied. Check the API key permissions.",
        429: "Rate limit reached. Try again later.",
    }
    message = (
        "StudioMeyer is temporarily unavailable."
        if status >= 500
        else messages.get(status, "Unexpected HTTP response from StudioMeyer.")
    )
    return _McpError(f"HTTP {status}: {message}")


def _parse_json(data: bytes) -> object:
    def reject_constant(_value):
        raise ValueError("Invalid JSON constant")

    try:
        return json.loads(data.decode("utf-8"), parse_constant=reject_constant)
    except (ValueError, RecursionError):
        raise _McpError("Invalid MCP JSON response.") from None


def _matching_message(payload: object, request_id: int) -> dict | None:
    messages = payload if isinstance(payload, list) else [payload]
    for message in messages:
        if (
            isinstance(message, dict)
            and message.get("jsonrpc") == "2.0"
            and type(message.get("id")) is int
            and message["id"] == request_id
        ):
            return message
    return None


class _McpClient:
    def __init__(self, base_url: str, api_key: str, timeout_seconds: float):
        if not api_key or not api_key.strip():
            raise _McpError("Set the API key in the plugin Valves.")
        if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", api_key):
            raise _McpError("The API key contains invalid characters.")
        self.url = _validate_url(base_url)
        self.api_key = api_key
        self.deadline = time.monotonic() + timeout_seconds
        self.session_id: str | None = None
        self.protocol_version: str | None = None
        self.next_id = 1
        # Explicit destination only. Never forward a bearer to redirects or proxies.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )

    def _remaining(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise _McpError("Timeout contacting StudioMeyer.")
        return remaining

    def _read_message(self, response, request_id: int) -> dict:
        media_type = response.headers.get_content_type()
        if media_type == "application/json":
            data = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(data) > _MAX_RESPONSE_BYTES:
                raise _McpError("MCP response exceeded the size limit.")
            message = _matching_message(_parse_json(data), request_id)
            if message is not None:
                return message
        elif media_type == "text/event-stream":
            data_lines = []
            size = 0
            while True:
                self._remaining()
                line = response.readline(_MAX_RESPONSE_BYTES - size + 1)
                size += len(line)
                if size > _MAX_RESPONSE_BYTES:
                    raise _McpError("MCP response exceeded the size limit.")
                if not line or not line.rstrip(b"\r\n"):
                    if data_lines and any(data_lines):
                        message = _matching_message(
                            _parse_json(b"\n".join(data_lines)), request_id
                        )
                        if message is not None:
                            return message
                    data_lines.clear()
                    if not line:
                        break
                elif line.startswith(b"data:"):
                    data_lines.append(line[5:].removeprefix(b" ").rstrip(b"\r\n"))
                elif line.rstrip(b"\r\n") == b"data":
                    data_lines.append(b"")
        else:
            raise _McpError("Unexpected MCP response content type.")
        raise _McpError("MCP response did not contain the matching JSON-RPC ID.")

    def _rpc(self, method: str, params: dict | None = None, notification: bool = False) -> dict:
        payload = {"jsonrpc": "2.0", "method": method}
        request_id = self.next_id
        if not notification:
            payload["id"] = request_id
            self.next_id += 1
        if params is not None:
            payload["params"] = params
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": _USER_AGENT,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload, allow_nan=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with self.opener.open(request, timeout=self._remaining()) as response:
                if not 200 <= response.status < 300:
                    raise _http_error(response.status)
                session_id = response.headers.get("Mcp-Session-Id")
                if session_id:
                    self.session_id = session_id
                if notification:
                    return {}
                message = self._read_message(response, request_id)
                if "error" in message:
                    error = message["error"]
                    code = error.get("code") if isinstance(error, dict) else None
                    safe_code = str(code) if type(code) is int else "unknown"
                    raise _McpError(f"MCP JSON-RPC error {safe_code}. Check arguments and key scope.")
                result = message.get("result")
                if not isinstance(result, dict):
                    raise _McpError("Invalid MCP result.")
                if method == "initialize":
                    version = result.get("protocolVersion")
                    header_version = response.headers.get("MCP-Protocol-Version")
                    if version not in _SUPPORTED_VERSIONS or (
                        header_version and header_version != version
                    ):
                        raise _McpError("Unsupported MCP protocol version.")
                    self.protocol_version = version
                return result
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            raise _http_error(status) from None
        except (TimeoutError, urllib.error.URLError, OSError):
            raise _McpError("Network error or timeout contacting StudioMeyer.") from None

    def run(self, method: str, params: dict) -> dict:
        self._rpc(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "StudioMeyer OpenWebUI", "version": "0.1.0"},
            },
        )
        self._rpc("notifications/initialized", notification=True)
        result = self._rpc(method, params)
        if result.get("isError") is True:
            raise _McpError("StudioMeyer rejected the tool call. Check arguments and key scope.")
        if method == "tools/call":
            content = result.get("content")
            structured = result.get("structuredContent")
            if (
                (content is None and structured is None)
                or (content is not None and not isinstance(content, list))
                or (
                    isinstance(content, list)
                    and any(
                        not isinstance(item, dict)
                        or not isinstance(item.get("type"), str)
                        or (item.get("type") == "text" and not isinstance(item.get("text"), str))
                        for item in content
                    )
                )
                or (structured is not None and not isinstance(structured, (dict, list)))
            ):
                raise _McpError("Invalid MCP tool result.")
        return result


async def _mcp_request(valves, method: str, params: dict) -> dict:
    def run():
        client = _McpClient(valves.base_url, valves.api_key, valves.timeout_seconds)
        return client.run(method, params)

    try:
        return await asyncio.wait_for(asyncio.to_thread(run), timeout=valves.timeout_seconds)
    except _McpError as error:
        raise _McpError(_redact(str(error), valves.api_key)) from None
    except TimeoutError:
        raise _McpError("Timeout contacting StudioMeyer.") from None
    except Exception:
        # Never pass remote response bodies, URLs or exception details to the chat.
        raise _McpError("Invalid response or configuration contacting StudioMeyer.") from None


class _ConnectionValves(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, validate_assignment=True, validate_default=True)

    api_key: str = Field(
        default="",
        description="StudioMeyer API key. Set this in the plugin Valves.",
        repr=False,
        json_schema_extra={"input": {"type": "password"}},
    )
    base_url: str
    timeout_seconds: float = Field(default=20, gt=0, le=120, description="Total request timeout in seconds.")

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return _validate_url(value)


class Tools:
    class Valves(_ConnectionValves):
        base_url: str = Field(
            default="https://rag.studiomeyer.io/mcp",
            description="StudioMeyer RAG MCP endpoint.",
        )

    def __init__(self):
        self.valves = self.Valves()

    async def _call(self, name: str, arguments: dict, *, write: bool = False) -> str:
        valves = self.valves.model_copy()
        arguments = {key: value for key, value in arguments.items() if value is not None}
        if write:
            arguments.setdefault("idempotencyKey", str(uuid4()))
        try:
            result = await _mcp_request(valves, "tools/call", {"name": name, "arguments": arguments})
            if write:
                result = {"idempotencyKey": arguments["idempotencyKey"], "result": result}
            return _safe_json(result, valves.api_key)
        except Exception as error:
            message = str(error) if isinstance(error, _McpError) else "Invalid RAG tool input or response."
            if write:
                message += (
                    f" Idempotency key: {arguments['idempotencyKey']}. "
                    "Check state before retrying with the same key."
                )
            return _redact("Error: " + message, valves.api_key)

    async def search_documents(
        self,
        query: str,
        limit: int | None = None,
        collection: str | None = None,
        project: str | None = None,
        language: Literal["de", "en", "es", "unknown"] | None = None,
        includeHistory: bool | None = None,
        includeArchived: bool | None = None,
        mode: Literal["hybrid", "lexical"] | None = None,
        entity: str | None = None,
        includeMemory: bool | None = None,
        memoryTimeoutMs: int | None = None,
        compact: bool | None = None,
        verbose: bool | None = None,
        rerank: bool | None = None,
        embeddingProvider: Literal["auto", "primary", "fallback"] | None = None,
        since: str | None = None,
        until: str | None = None,
        ingestedSince: str | None = None,
        ingestedUntil: str | None = None,
    ) -> str:
        """
        Search document evidence. Fetch returned passage IDs to verify sources before citing.
        Report missing or partial evidence accurately.
        :param query: Search query (1 to 4000 characters).
        :param limit: Maximum results, 1 to 20.
        :param collection: Restrict to a collection.
        :param project: Restrict to a project.
        :param language: Document language.
        :param includeHistory: Include historical revisions.
        :param includeArchived: Include archived documents.
        :param mode: Hybrid or lexical search.
        :param entity: Restrict search to an entity.
        :param includeMemory: Include concise knowledge graph facts if configured by the service.
        :param memoryTimeoutMs: Memory search deadline, 100 to 5000 milliseconds.
        :param compact: Return compact search results.
        :param verbose: Return full source anchors and diagnostic ranks.
        :param rerank: Request server-side reranking if enabled.
        :param embeddingProvider: Select the automatic, primary or fallback index.
        :param since: Minimum content date (UTC ISO 8601 timestamp).
        :param until: Maximum content date (UTC ISO 8601 timestamp).
        :param ingestedSince: Minimum ingestion date (UTC ISO 8601 timestamp).
        :param ingestedUntil: Maximum ingestion date (UTC ISO 8601 timestamp).
        """
        return await self._call("search", {
            "query": query, "limit": limit, "collection": collection, "project": project,
            "language": language, "includeHistory": includeHistory, "includeArchived": includeArchived,
            "mode": mode, "entity": entity, "includeMemory": includeMemory,
            "memoryTimeoutMs": memoryTimeoutMs, "compact": compact, "verbose": verbose,
            "rerank": rerank, "embeddingProvider": embeddingProvider, "since": since, "until": until,
            "ingestedSince": ingestedSince, "ingestedUntil": ingestedUntil,
        })

    async def fetch_document(
        self,
        passageId: str | None = None,
        documentId: str | None = None,
        revisionId: str | None = None,
        start: int | None = None,
        maxChars: int | None = None,
        includeImage: bool | None = None,
    ) -> str:
        """
        Fetch an exact source passage or a range of an immutable document revision.
        :param passageId: Exact passage ID returned by search. Use without document ID or range.
        :param documentId: Document UUID. Use when fetching a document range.
        :param revisionId: Optional revision UUID when using documentId.
        :param start: Starting UTF-16 offset, zero or greater.
        :param maxChars: Maximum characters to fetch, 1 to 64000.
        :param includeImage: Include resized image data when available.
        """
        if bool(passageId) == bool(documentId):
            return "Error: Provide exactly one of passageId or documentId."
        if passageId and any(value is not None for value in (revisionId, start, maxChars)):
            return "Error: Use revisionId, start and maxChars only with documentId."
        return await self._call("fetch", {
            "passageId": passageId, "documentId": documentId, "revisionId": revisionId,
            "start": start, "maxChars": maxChars, "includeImage": includeImage,
        })

    async def list_documents(
        self,
        limit: int | None = None,
        cursor: str | None = None,
        collection: str | None = None,
        project: str | None = None,
        status: str | None = None,
        sourceStatus: Literal[
            "active", "draft", "candidate", "historical", "superseded", "archived",
            "deprecated", "unknown"
        ] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> str:
        """
        List documents and pagination cursors, optionally filtered by archive metadata.
        :param limit: Page size, 1 to 100.
        :param cursor: Cursor from the previous page.
        :param collection: Restrict to a collection.
        :param project: Restrict to a project.
        :param status: Legacy status filter, including index status and lifecycle.
        :param sourceStatus: Canonical source status.
        :param since: Minimum content date (UTC ISO 8601 timestamp).
        :param until: Maximum content date (UTC ISO 8601 timestamp).
        """
        return await self._call("list_documents", {
            "limit": limit, "cursor": cursor, "collection": collection, "project": project,
            "status": status, "sourceStatus": sourceStatus, "since": since, "until": until,
        })

    async def document_outline(self, documentId: str, revisionId: str | None = None) -> str:
        """
        List headings and original offsets in a document revision.
        :param documentId: Document UUID.
        :param revisionId: Optional revision UUID.
        """
        return await self._call("outline", {"documentId": documentId, "revisionId": revisionId})

    async def grep_documents(
        self,
        literal: str,
        limit: int | None = None,
        collection: str | None = None,
        project: str | None = None,
        includeArchived: bool | None = None,
    ) -> str:
        """
        Find a literal string in archived source documents.
        :param literal: Literal text to find (1 to 1000 characters).
        :param limit: Maximum hits, 1 to 20.
        :param collection: Restrict to a collection.
        :param project: Restrict to a project.
        :param includeArchived: Include archived documents.
        """
        return await self._call("grep", {
            "literal": literal, "limit": limit, "collection": collection,
            "project": project, "includeArchived": includeArchived,
        })

    async def save_report(
        self,
        title: str,
        content: str,
        idempotencyKey: str | None = None,
        collection: str | None = None,
        project: str | None = None,
        language: Literal["de", "en", "es", "unknown"] | None = None,
        metadata: dict | None = None,
        derivedFrom: dict | None = None,
    ) -> str:
        """
        Create an immutable report and enqueue indexing jobs. Call only when the user requests saving.
        Use archive_status to verify completion. Reuse the same idempotency key for retries.
        :param title: Report title, 1 to 200 characters.
        :param content: Report text, up to 1048576 characters.
        :param idempotencyKey: Stable operation key (8 to 200 characters). Generated and returned if omitted.
        :param collection: Destination collection. Omit to use the service default.
        :param project: Destination project. Omit to use the service default.
        :param language: Report language.
        :param metadata: Optional metadata object, including canonical source status.
        :param derivedFrom: Optional source object with documentId and revisionId plus optional chunkId/start/end.
        """
        return await self._call("save_report", {
            "title": title, "content": content, "idempotencyKey": idempotencyKey,
            "collection": collection, "project": project, "language": language,
            "metadata": metadata, "derivedFrom": derivedFrom,
        }, write=True)

    async def revise_report(
        self,
        documentId: str,
        expectedRevision: str,
        expectedStateVersion: int,
        content: str,
        reason: str,
        idempotencyKey: str | None = None,
        metadata: dict | None = None,
    ) -> str:
        """
        Create a new managed report revision when the user requests a change.
        Read current state with archive_status first. Stale state is rejected.
        :param documentId: Document UUID.
        :param expectedRevision: Current revision UUID from archive_status.
        :param expectedStateVersion: Current positive state version from archive_status.
        :param content: Full revised report text, up to 1048576 characters.
        :param reason: Reason for the change, 1 to 200 characters.
        :param idempotencyKey: Stable operation key (8 to 200 characters). Generated and returned if omitted.
        :param metadata: Optional metadata updates for the report.
        """
        return await self._call("revise_report", {
            "documentId": documentId, "expectedRevision": expectedRevision,
            "expectedStateVersion": expectedStateVersion, "content": content, "reason": reason,
            "idempotencyKey": idempotencyKey, "metadata": metadata,
        }, write=True)

    async def archive_status(
        self,
        documentId: str | None = None,
        jobId: str | None = None,
        operationId: str | None = None,
    ) -> str:
        """
        Read document state, indexing job, durable operation, or service health if no ID is supplied.
        :param documentId: Document UUID for revision and state.
        :param jobId: Ingestion job UUID.
        :param operationId: Durable memory-link operation UUID.
        """
        return await self._call("status", {
            "documentId": documentId, "jobId": jobId, "operationId": operationId,
        })
