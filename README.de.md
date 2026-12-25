# StudioMeyer Open WebUI Plugins

[English](README.md) | [Deutsch](README.de.md)

Verbinde Open WebUI mit StudioMeyer Memory, einem Knowledge Graph für langfristigen Kontext, und StudioMeyer RAG, einem Dokumentenarchiv für Quellenrecherche und versionierte Berichte.

## Plugins

Lade die gewünschte Python-Datei aus dem [Release v0.1.0](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/tag/v0.1.0) herunter. Jedes Plugin ist eigenständig und verwendet die Python-Standardbibliothek sowie Pydantic, das in Open WebUI bereits enthalten ist.

| Plugin | Typ | Download |
| --- | --- | --- |
| StudioMeyer Memory Filter | Function / Filter | [studiomeyer_memory_filter.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_memory_filter.py) |
| StudioMeyer RAG Tool | Workspace Tool | [studiomeyer_rag_tool.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_rag_tool.py) |
| StudioMeyer Memory Tool | Workspace Tool | [studiomeyer_memory_tool.py](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_memory_tool.py) |

## Voraussetzungen

- Open WebUI v0.14.3 oder neuer. Die Kompatibilitätsprüfung verwendet v0.14.3.
- Ein StudioMeyer-Konto mit API-Schlüssel für den jeweiligen Dienst und den benötigten Berechtigungen.
- HTTPS-Zugriff vom Open-WebUI-Server auf StudioMeyer.
- Für Workspace Tools muss die optionale Open WebUI Tool Sandbox auf der Instanz deaktiviert sein. Die Plugins verwenden `urllib`, das in der Sandbox nicht verfügbar ist. Filter Functions sind von dieser Sandbox nicht betroffen.

## 1. StudioMeyer Memory Filter installieren

1. Melde dich als Administrator in Open WebUI an.
2. Öffne **Admin Panel > Functions** (auch unter **Settings > Functions**).
3. Erstelle über **+** eine Function mit dem Namen **StudioMeyer Memory Filter**. Füge die gesamte heruntergeladene Datei `studiomeyer_memory_filter.py` in den Python-Editor ein und speichere.
4. Öffne die **Valves** der Function (Einstellungen/Zahnrad). Trage deinen StudioMeyer Memory API-Schlüssel in das Passwortfeld `api_key` ein. Die Standardadresse in `base_url` kannst du beibehalten, sofern du keinen anderen autorisierten Endpunkt verwendest. Speichere die Valves.
5. Schalte **Enabled** ein. Für alle Modelle kannst du im ⋯-Menü **Global** aktivieren. Wenn der Filter nur für bestimmte Modelle gelten soll, lasse Global aus, öffne **Workspace > Models**, bearbeite das jeweilige Modell, wähle unter **Filters** den **StudioMeyer Memory Filter** und speichere.
6. Starte einen Chat mit einem Modell, für das der Filter aktiviert ist, und frage nach einem Thema aus deinem Knowledge Graph.

Vor dem ersten Modellaufruf jedes Chat-Turns fragt der Filter anhand des letzten Nutzertexts in Memory nach. Wenn Open WebUI den ursprünglichen Prompt in Metadaten bereitstellt, wird dieser bevorzugt. Bei Nachrichten mit angehängten Bildern verarbeitet der Filter die Textteile. Er fügt den begrenzten Memory-Kontext als nicht vertrauenswürdiges Referenzmaterial in den System-Prompt ein. Vorhandene Systemanweisungen und Nachrichten bleiben erhalten. Bei einem erneuten Durchlauf erkennt der Filter einen bereits eingefügten Block.

### Valves des Filters

| Valve | Standard | Zweck |
| --- | --- | --- |
| `api_key` | leer | Memory API-Schlüssel, im Passwortfeld der Valves eintragen |
| `base_url` | `https://memory.studiomeyer.io/mcp-base` | Memory MCP-Endpunkt |
| `enable_recall` | `true` | Automatischen Memory-Abruf aktivieren |
| `recall_limit` | `5` | Maximale angefragte Trefferzahl (1–100) |
| `max_context_chars` | `4000` | Maximale Zeichenanzahl des eingefügten Blocks (256–100000) |
| `timeout_seconds` | `8` | Zeitlimit für den Abruf in Sekunden (größer 0, bis 120) |
| `fail_open` | `true` | Chat bei Fehlern oder fehlendem Schlüssel fortsetzen |

Der Filter bietet zusätzlich eine benutzerspezifische UserValve `enable_recall` mit dem Standardwert `true`. Nutzer können den Abruf in ihren Function-/User-Valve-Einstellungen abschalten. Wenn `fail_open` deaktiviert ist, endet die Anfrage bei einem Abruffehler mit einer Fehlermeldung ohne API-Schlüssel.

## 2. StudioMeyer RAG Tool installieren

1. Öffne **Workspace > Tools** mit einem Konto, das Tools erstellen darf.
2. Erstelle über **+** ein Tool mit dem Namen **StudioMeyer RAG Tool**. Füge die gesamte heruntergeladene Datei `studiomeyer_rag_tool.py` in den Editor ein und speichere.
3. Öffne die **Valves** des Tools. Trage deinen RAG API-Schlüssel in `api_key` ein, behalte die Standardadresse in `base_url` bei und speichere.
4. Aktiviere das Tool im Chat oder beim gewünschten Modell unter **Workspace > Models** in dessen Tools-Auswahl. Verwende ein Modell, das Tool Calling unterstützt.
5. Bitte das Modell, nach Belegen im Archiv zu suchen und die zugehörigen Quellpassagen vor dem Zitieren abzurufen.

| Open-WebUI-Methode | StudioMeyer-RAG-Operation |
| --- | --- |
| `search_documents` | Nach Belegen suchen, optional nach Sammlung, Projekt, Sprache, Datum und Historie filtern |
| `fetch_document` | Passage anhand ihrer ID oder einen Bereich einer Dokumentrevision abrufen |
| `list_documents` | Dokumente mit Pagination und Filtern auflisten |
| `document_outline` | Überschriften und Offsets eines Dokuments abrufen |
| `grep_documents` | Nach wörtlichem Text suchen |
| `save_report` | Unveränderlichen Bericht speichern und Indexierung anstoßen |
| `revise_report` | Neue Berichtsrevision mit Prüfung des aktuellen Zustands erstellen |
| `archive_status` | Dokumentzustand, Indexierungsjobs, Operationen oder Dienststatus abfragen |

Für eine Revision zuerst mit `archive_status` die aktuelle Revision und Zustandsversion abrufen. Beide Werte zusammen mit dem neuen Inhalt und der Änderungsbegründung übergeben. Die Schreibmethoden akzeptieren einen `idempotencyKey`. Wird er weggelassen, erzeugt das Plugin eine UUID und gibt sie im Ergebnis oder in der Fehlermeldung zurück. Bei unklarem Ausgang zunächst den Zustand prüfen und für einen erneuten Aufruf denselben Schlüssel mit denselben Argumenten verwenden. Schreibvorgänge werden vom Plugin nie automatisch wiederholt. Beim Speichern das gewünschte Projekt und die Sammlung angeben, andernfalls gelten die Standardwerte des Dienstes.

## 3. StudioMeyer Memory Tool installieren

Folge den obigen Schritten für Workspace Tools mit der Datei `studiomeyer_memory_tool.py`, dem Namen **StudioMeyer Memory Tool** und deinem Memory API-Schlüssel. Aktiviere das Tool im Chat oder beim Modell.

- `nex_search` durchsucht den Graphen anhand von `query` und `limit`.
- `nex_entity_open` ruft Informationen zu einer Entity ab.
- `nex_entity_observe` speichert Fakten zu einer Entity.
- `nex_learn` erfasst eine Lehre oder Korrektur.
- `memory_tool_schema` liest das aktuelle Eingabeschema einer dieser vier Operationen vom konfigurierten MCP-Dienst.

Anhand des aktuellen Schemas das JSON-Objekt für `arguments_json` erstellen. Auch zusätzliche Suchparameter lassen sich in diesem Feld übergeben. Schreiboperationen erfordern einen API-Schlüssel mit entsprechenden Berechtigungen.

### Valves der Tools

| Valve | Standard | Zweck |
| --- | --- | --- |
| `api_key` | leer | Memory- oder RAG API-Schlüssel im Passwortfeld |
| `base_url` | `https://rag.studiomeyer.io/mcp` oder `https://memory.studiomeyer.io/mcp-base` | Endpunkt des jeweiligen Dienstes |
| `timeout_seconds` | `20` | Zeitlimit pro Aufruf in Sekunden (größer 0, bis 120) |

Trage den von StudioMeyer erhaltenen Schlüssel anstelle eines Platzhalters wie `<DEIN_API_SCHLUESSEL>` ein. Halte Schlüssel aus dem Quellcode-Editor, Modell-Prompts und Chatnachrichten heraus.

## Datenschutz und Berechtigungen

StudioMeyer Memory und StudioMeyer RAG werden bei Hetzner in Nürnberg, Deutschland (EU), gehostet. Bei aktivem Filter wird der letzte Nutzertext an StudioMeyer Memory gesendet. Die Tools senden ihre Aufrufargumente an den jeweiligen StudioMeyer-Dienst. Dazu können Suchanfragen, Dokument-IDs, Entity-Daten, Berichtsinhalte oder Metadaten gehören. Die abgerufenen Informationen werden Teil des Kontexts, den der konfigurierte Modellanbieter erhält.

Valves sind eine gemeinsame Plugin-Konfiguration. Jeder Nutzer mit Zugriff auf das aktivierte Plugin kann die konfigurierten Zugangsdaten im Rahmen der angebotenen Operationen nutzen. Begrenze den Zugriff auf berechtigte Nutzer und Modelle, verwende sparsam berechtigte API-Schlüssel und aktiviere den Filter nur dann global, wenn alle betroffenen Nutzer Zugriff auf das zugehörige Memory haben dürfen. Schreib-Tools können bei entsprechender Berechtigung und Aufruf durch das Modell Daten dauerhaft bei StudioMeyer speichern. Verwende sie nur für autorisierte Daten und Vorgänge.

## Technik und Entwicklung

Die Plugins nutzen MCP Streamable HTTP mit Initialisierung, Session- und Protokollversions-Headern, JSON- und SSE-Antworten sowie begrenzter Antwortgröße. HTTPS mit Zertifikatsprüfung ist Pflicht (HTTP ist zu Testzwecken für localhost und 127.0.0.1 erlaubt). Weiterleitungen und Umgebungs-Proxys sind deaktiviert. Der konfigurierte Schlüssel wird in Tool-Ergebnissen und Fehlermeldungen maskiert. HTTP-Aufrufe werden mit einem Zeitlimit außerhalb des asynchronen Event-Loops ausgeführt.

Die lokalen Tests lassen sich mit diesen Befehlen ausführen.

```bash
uv venv
uv pip install 'pydantic>=2,<3' pytest
.venv/bin/python -m pytest -q
```

Für die optionale Kompatibilitätsprüfung vor dem Testlauf den öffentlichen Quellcode von v0.14.3 in die lokal ignorierten Dateien laden.

```bash
curl -fsSL https://raw.githubusercontent.com/open-webui/open-webui/v0.14.3/backend/open_webui/utils/plugin.py -o .owui-plugin-source.py
curl -fsSL https://raw.githubusercontent.com/open-webui/open-webui/v0.14.3/backend/open_webui/utils/tools.py -o .owui-tools-source.py
.venv/bin/python -m pytest -q
```

Die Prüfung führt den Frontmatter-Parser, den Source-Upgrader, die Ladefunktionen und die Tool-Schema-Erzeugung des offiziellen Open-WebUI-Codes isoliert aus. Instanzeinstellungen und Abhängigkeitsinstallation werden lokal ersetzt. Eine laufende Open-WebUI-Instanz und authentifizierte StudioMeyer-Aufrufe sind nicht Teil der lokalen Testsuite. Der Mock-Server prüft den tatsächlichen HTTP-Ablauf und die Fehlerfälle.

Siehe die offizielle [Open WebUI Plugin-Entwicklung](https://docs.openwebui.com/reference/plugins/), [Functions](https://docs.openwebui.com/reference/plugins/functions/), [Tools](https://docs.openwebui.com/reference/plugins/tools/), [Arguments and Valves](https://docs.openwebui.com/reference/plugins/arguments-and-valves/), [Release v0.14.3](https://github.com/open-webui/open-webui/releases/tag/v0.14.3).

## Community und Lizenz

Die fertigen Community-Eintragstexte auf Englisch und Deutsch liegen in [community/](community/).

[MIT-Lizenz](LICENSE) · [StudioMeyer](https://studiomeyer.io)
