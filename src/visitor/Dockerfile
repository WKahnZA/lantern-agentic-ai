# Build context = the repository root (deploy-visitor.ps1 passes it): the page and the agent travel together.
FROM python:3.12-slim
WORKDIR /app
COPY src/visitor/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/visitor/app ./app
COPY src/agents/echo_v0.py ./app/agents/echo_v0.py
# v0.6.11 (16 Oct 2026): the request traces' shared module (off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set)
COPY src/agents/app_telemetry.py ./app/agents/app_telemetry.py
ENV PORT=8000
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
