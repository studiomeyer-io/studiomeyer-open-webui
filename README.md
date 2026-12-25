# StudioMeyer Open WebUI Plugins

[English](README.md) | [Deutsch](README.de.md)

Connect Open WebUI to StudioMeyer Memory, a knowledge graph for long-term context, and StudioMeyer RAG, a document archive for evidence retrieval and managed reports.

## Plugins

Download the individual Python file from the [v0.1.0 release](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/tag/v0.1.0). Each plugin is self-contained and uses the Python standard library plus Pydantic, which Open WebUI already provides.

| Plugin | Type | Download |
| --- | --- | --- |
| StudioMeyer Memory Filter | Function / Filter | [studiomeyer_memory_filter.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_memory_filter.py) |
| StudioMeyer RAG Tool | Workspace Tool | [studiomeyer_rag_tool.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_rag_tool.py) |
| StudioMeyer Memory Tool | Workspace Tool | [studiomeyer_memory_tool.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_memory_tool.py) |

## Requirements

- Open WebUI v0.14.3 or later. Compatibility checks target v0.14.3.
- A StudioMeyer account with an API key for the respective service. Use a key with the permissions needed for your intended operations.
- Outbound HTTPS access from the Open WebUI server to StudioMeyer.
- For Workspace Tools, the optional Open WebUI Tool Sandbox must be disabled on the instance. The plugins use `urllib`, which the sandbox does not support. Filter Functions are unaffected by that sandbox.

## 1. Install the StudioMeyer Memory Filter

1. Sign in as an Open WebUI administrator.
2. Open **Admin Panel > Functions** (also shown as **Settings > Functions**).
3. Create a Function using the **+** button. Name it **StudioMeyer Memory Filter**, paste the entire downloaded `studiomeyer_memory_filter.py` into the Python editor, and save it.
4. Open the Function's **Valves** (settings/gear control). Enter your StudioMeyer Memory API key in the password field `api_key`. Keep the default `base_url` unless you have an authorized alternative endpoint. Save the Valves.
5. Switch **Enabled** on. For every model, enable **Global** in the Function's ⋯ menu. For selected models, leave Global off, open **Workspace > Models**, edit each chosen model, select **StudioMeyer Memory Filter** in **Filters**, and save.
6. Start a chat with an enabled model and ask about something in your memory graph.

Before the first model call of each chat turn, the filter searches Memory using the latest user text. When Open WebUI provides an original prompt in metadata, that text is preferred. The filter handles image-bearing messages by extracting their text parts. Retrieved content is bounded and marked as untrusted reference material in the system prompt. The existing system instructions and chat messages are preserved, and a repeated pass will skip an already inserted block.

### Filter Valves

| Valve | Default | Purpose |
| --- | --- | --- |
| `api_key` | empty | Memory API key, entered only in the Valves password field |
| `base_url` | `https://memory.studiomeyer.io/mcp-base` | Memory MCP endpoint |
| `enable_recall` | `true` | Enable automatic recall |
| `recall_limit` | `5` | Maximum search hits requested (1–100) |
| `max_context_chars` | `4000` | Maximum characters in the injected block (256–100000) |
| `timeout_seconds` | `8` | Total recall deadline in seconds (greater than 0, up to 120) |
| `fail_open` | `true` | Continue chatting if recall fails or the key is missing |

The filter also has a per-user `enable_recall` UserValve, enabled by default. Users can turn it off in their Function/user valve settings. With `fail_open` disabled, a recall error stops the request with a credential-safe error message.

## 2. Install the StudioMeyer RAG Tool

1. Open **Workspace > Tools** in Open WebUI with an account permitted to create tools.
2. Create a Tool using **+**, name it **StudioMeyer RAG Tool**, paste the entire downloaded `studiomeyer_rag_tool.py` into the editor, and save.
3. Open its **Valves** settings. Enter the RAG API key in `api_key`, leave `base_url` at the default, and save.
4. Enable the tool for the chat or the selected model (in **Workspace > Models**, edit the model and select the tool under Tools). Select a model capable of tool calling.
5. Ask the model to search for evidence in your archive and retrieve the source passages before citing them.

| Open WebUI method | StudioMeyer RAG operation |
| --- | --- |
| `search_documents` | Search evidence with optional collection, project, language, date and history filters |
| `fetch_document` | Read a passage by ID or a document revision by ID and range |
| `list_documents` | Browse the archive with pagination and filters |
| `document_outline` | Read document headings and offsets |
| `grep_documents` | Find literal text |
| `save_report` | Store an immutable report and enqueue indexing |
| `revise_report` | Create a report revision with optimistic state checks |
| `archive_status` | Check document state, indexing jobs, operations or service health |

For revisions, obtain the current revision and state version with `archive_status`, then provide both along with the updated content and reason. Both write methods accept an `idempotencyKey`. If omitted, the plugin generates a UUID and includes it in the returned result or error. For uncertain outcomes, check the operation state and reuse the same key with the same arguments when retrying. The plugin never automatically retries writes. When saving a report, specify the intended project and collection or the service's defaults will apply.

## 3. Install the StudioMeyer Memory Tool

Follow the Workspace Tool installation steps above using `studiomeyer_memory_tool.py`, the title **StudioMeyer Memory Tool**, and your Memory API key. Enable the tool in your chat or model.

- `nex_search` searches the graph using `query` and `limit`.
- `nex_entity_open` retrieves entity information.
- `nex_entity_observe` records facts on an entity.
- `nex_learn` records a learning or correction.
- `memory_tool_schema` reads the input schema of any of these four operations from the configured MCP service.

Use the live schema to construct the JSON object passed in `arguments_json`. The Memory tool accepts additional search arguments in that field as well. Write operations require a suitably scoped key.

### Tool Valves

| Valve | Default | Purpose |
| --- | --- | --- |
| `api_key` | empty | API key for Memory or RAG, entered in the password field |
| `base_url` | `https://rag.studiomeyer.io/mcp` or `https://memory.studiomeyer.io/mcp-base` | Endpoint for the respective service |
| `timeout_seconds` | `20` | Total call deadline in seconds (greater than 0, up to 120) |

For example, enter the key supplied by StudioMeyer where a placeholder such as `<YOUR_API_KEY>` would go. Keep keys out of the source editor, model prompts and chat messages.

## Privacy and permissions

StudioMeyer Memory and StudioMeyer RAG are hosted at Hetzner in Nuremberg, Germany (EU). When enabled, the filter sends the most recent user text to StudioMeyer Memory. The tools send their call arguments to the respective StudioMeyer service, which may include search queries, document identifiers, entity data, report content or metadata. The retrieved information is included in the context visible to the configured model provider.

Valves are shared plugin configuration. Users with access to the enabled plugin can use the configured credentials within the operations it exposes. Restrict access to the appropriate users and models, use narrowly scoped keys, and enable the filter globally only when all affected users may access the associated Memory. Write tools can persist data in StudioMeyer when invoked by a model with a suitable key. Use these tools only for authorized data and operations.

## Technical details and development

The transport uses MCP Streamable HTTP with initialization, session and protocol-version headers, JSON and SSE responses, and a bounded response size. It uses HTTPS with certificate validation (plain HTTP is permitted for localhost and 127.0.0.1 for testing). Redirects and environment proxies are disabled, and the configured credential is masked in tool results and error strings. Calls run off the async event loop with a configured deadline.

Run the local tests with the following commands.

```bash
uv venv
uv pip install 'pydantic>=2,<3' pytest
.venv/bin/python -m pytest -q
```

For the optional compatibility checks, retrieve the public v0.14.3 source into ignored local files before running the suite.

```bash
curl -fsSL https://raw.githubusercontent.com/open-webui/open-webui/v0.14.3/backend/open_webui/utils/plugin.py -o .owui-plugin-source.py
curl -fsSL https://raw.githubusercontent.com/open-webui/open-webui/v0.14.3/backend/open_webui/utils/tools.py -o .owui-tools-source.py
.venv/bin/python -m pytest -q
```

These checks execute the upstream frontmatter parser, source upgrader, plugin loading and tool schema functions in isolation, using local substitutes for instance configuration and dependency setup. A running Open WebUI server and authenticated StudioMeyer calls are outside the local test suite. The mock server tests the actual HTTP request sequence and error paths.

See the official [Open WebUI plugin development](https://docs.openwebui.com/reference/plugins/), [Functions](https://docs.openwebui.com/reference/plugins/functions/), [Tools](https://docs.openwebui.com/reference/plugins/tools/), [Arguments and Valves](https://docs.openwebui.com/reference/plugins/arguments-and-valves/), [v0.14.3 release](https://github.com/open-webui/open-webui/releases/tag/v0.14.3).

## Community and license

Ready-to-use English and German community listing texts are in [community/](community/).

[MIT License](LICENSE) · [StudioMeyer](https://studiomeyer.io)
