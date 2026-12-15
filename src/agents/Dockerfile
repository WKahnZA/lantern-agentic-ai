# The agent host (src/agents) - runs the assistants on objects that asked for them. Built in Azure by infra/deploy-host.ps1;
# the image carries src/agents (incl. trace_sources.py, the external-source layer, and trace_core.py, the provenance assistant - forgotten: the host crashed after Cachet) and data/load_events.py (the shared store client). No keys baked in: identity and the gateway
# key arrive as environment settings on the container app.
FROM python:3.15-slim
WORKDIR /app
COPY src/agents/requirements-host.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY data/load_events.py /app/data/load_events.py
# app_telemetry.py, the request traces' shared module (U9; off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set)
COPY src/agents/folio_core.py src/agents/folio_agent.py src/agents/folio_tools.py src/agents/trace_sources.py src/agents/trace_core.py src/agents/cachet_core.py src/agents/app_telemetry.py src/agents/host.py /app/src/agents/
# Trace's model step - read only when TRACE_MODEL is on (off by default); 52b: no Foundry agent module: the agent module is back - used only when
# TRACE_AGENT_NAME is set (production); a module left out crashed the host
COPY src/agents/trace_model.py src/agents/trace_agent.py /app/src/agents/
# Cachet licences - the tier rules and the museum's rate card (fictional). The open-licence photograph list is OPTIONAL: the glob
# copies it when the repo has it (data/curated/images_open_licence.json is produced by make_discovery_pool / mirror_images on a
# workstation) and the build does not fail when it is absent - the host then reads the licence from the ledger
# (MediaAttached.licence, written by data/attach_open_licences.py). Both files must be un-ignored in .dockerignore (lesson:
# the first build failed because the ignore list excluded data/fixtures/** and data/curated/**).
COPY src/agents/licensing.py /app/src/agents/licensing.py
COPY src/agents/judge_core.py src/agents/model_route.py /app/src/agents/
# the research sources added on the Workbench's Sources page - ONE file, the Workbench's; Trace imports it as source_kinds
COPY src/workbench/app/source_kinds.py /app/src/agents/source_kinds.py
COPY data/fixtures/licence-rate-card.json /app/data/fixtures/licence-rate-card.json
# The curated files are optional: without them the image still builds, and Folio's authority list is empty.
COPY data/curated/PUT-CURATED-FILES-HERE.md data/curated/authorities.jso[n] data/curated/images_open_licence.jso[n] /app/data/curated/
ENV PYTHONUNBUFFERED=1
CMD ["python", "src/agents/host.py", "--listen", "--interval", "10"]
