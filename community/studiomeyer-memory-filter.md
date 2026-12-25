# StudioMeyer Memory Filter

Type: Function (Filter)

Version: 0.1.0

Tags: open-webui, filter, mcp, memory, knowledge-graph, studiomeyer

[Python file](https://github.com/studiomeyer-io/studiomeyer-open-webui/releases/download/v0.1.0/studiomeyer_memory_filter.py) · [Documentation](https://github.com/studiomeyer-io/studiomeyer-open-webui)

## English

**Short description**

Automatically recall relevant StudioMeyer Memory facts before each chat turn.

**Description**

Give your Open WebUI chats access to existing knowledge in StudioMeyer Memory. The filter searches your knowledge graph for the latest user text and adds a bounded context block to the model's system prompt.

Install it as a Function in the Admin Panel, enter your StudioMeyer Memory API key in Valves, and enable it globally or for selected models. Choose the recall limit, context size and timeout. Users can disable recall individually. With the default fail-open setting, chats continue if the Memory service is unavailable or the key is missing.

The plugin is a single Python file and requires no additional pip packages. StudioMeyer Memory is hosted at Hetzner in Nuremberg, Germany (EU). The most recent user text is sent to StudioMeyer when recall is enabled.

## Deutsch

**Kurzbeschreibung**

Relevante Fakten aus StudioMeyer Memory vor jedem Chat-Turn automatisch abrufen.

**Beschreibung**

Nutze vorhandenes Wissen aus StudioMeyer Memory in deinen Open-WebUI-Chats. Der Filter durchsucht deinen Knowledge Graph anhand des letzten Nutzertexts und ergänzt den System-Prompt des Modells um einen begrenzten Kontextblock.

Installiere das Plugin als Function im Admin Panel, hinterlege deinen StudioMeyer Memory API-Schlüssel in den Valves und aktiviere den Filter global oder für ausgewählte Modelle. Trefferzahl, Kontextgröße und Zeitlimit sind einstellbar. Nutzer können den Abruf individuell ausschalten. Mit der standardmäßig aktiven Fail-open-Einstellung laufen Chats auch bei einem Ausfall oder fehlendem Schlüssel weiter.

Das Plugin besteht aus einer einzigen Python-Datei und benötigt keine zusätzlichen pip-Pakete. StudioMeyer Memory wird bei Hetzner in Nürnberg, Deutschland (EU), gehostet. Bei aktiviertem Abruf wird der letzte Nutzertext an StudioMeyer gesendet.
