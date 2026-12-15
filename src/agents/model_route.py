"""model_route.py - one model call for a model step in the agent host (unit 53, 21 Oct 2026: Loupe's judge).

The route is the host's own (folio_v0.build_agent, ADR-005): through the gateway when APIM_GATEWAY_URL and APIM_SUBSCRIPTION_KEY are
set - the staff key, so API Management counts, caps and logs the call - and direct to the model deployment by the host's identity
only as the fallback (or when no gateway is set, as on the dev box). The wire format is the one the gateway's API already serves:
POST {gateway}/models/openai/deployments/<name>/chat/completions?api-version=... with the header api-key (apim.bicep), or the same
path on AZURE_OPENAI_ENDPOINT with an Entra token.

A model step never waits past its time budget: the budget is one deadline for every route tried. Whatever goes wrong - a time-out,
a refusal (content filter), an HTTP error, an empty answer - raises ModelStepError with its kind and a plain reason; the caller
then keeps the rules' result as today and records why the model step did not count.

Tested offline with recorded answers (src/agents/tests/test_loupe_judge.py): `post` and `bearer` are module
functions a test replaces; nothing here opens a socket at import.

v1.1 (21 Oct 2026, unit 57 - the production design, Alex 18:55: "C: production only"): APIM_MODELS_URL, when set, is the gateway's
models URL taken whole - in production the staff project's AI Gateway URL from the Foundry portal, with that project's key in
APIM_SUBSCRIPTION_KEY - instead of {APIM_GATEWAY_URL}/models. Loupe's judge stays a direct call (one judgement, no tools): through the AI
Gateway in the staff project, not a hosted agent. Unset (the demo): exactly v1.0.
"""
from __future__ import annotations
import json, os, socket, time, urllib.error, urllib.request

VERSION = "model-route-v1.1-2026-10-21"   # v1.1 (unit 57): APIM_MODELS_URL - the project's AI Gateway URL taken whole; unset = v1.0
# v1.0 line kept: VERSION = "model-route-v1.0-2026-10-21"
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"


class ModelStepError(RuntimeError):
    """kind: timeout · refused · error · empty. The message is a plain reason, never a key or a token."""
    def __init__(self, kind: str, reason: str, tried: list | None = None):
        super().__init__(reason)
        self.kind, self.reason, self.tried = kind, reason, list(tried or [])


def deployment_default() -> str:
    return os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5.4")


def routes() -> list[str]:
    """The routes in order: the gateway first when it is set (with its key), then direct by identity as the fallback."""
    gateway = os.environ.get("APIM_GATEWAY_URL", "").strip()
    key = os.environ.get("APIM_SUBSCRIPTION_KEY", "").strip()
    return ["gateway", "direct"] if (gateway and key) else ["direct"]


_cred = None


def bearer() -> str:
    """An Entra token for the model endpoint, by the host's identity (id-agents on Container Apps; az login on the dev box)."""
    global _cred
    if _cred is None:
        from azure.identity import DefaultAzureCredential
        _cred = DefaultAzureCredential(process_timeout=90)
    return _cred.get_token(COGNITIVE_SCOPE).token


def post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={**headers, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def models_base() -> str:
    """v1.1 (unit 57): the gateway's models URL - APIM_MODELS_URL taken whole when set (the project's AI Gateway), else {APIM_GATEWAY_URL}/models."""
    return os.environ.get("APIM_MODELS_URL", "").strip().rstrip("/") or (os.environ["APIM_GATEWAY_URL"].strip().rstrip("/") + "/models")


def _target(route: str, deployment: str) -> tuple[str, dict]:
    path = f"/openai/deployments/{deployment}/chat/completions?api-version={API_VERSION}"
    if route == "gateway":
        return models_base() + path, {"api-key": os.environ["APIM_SUBSCRIPTION_KEY"].strip()}
    return AOAI_ENDPOINT.rstrip("/") + path, {"Authorization": "Bearer " + bearer()}


def _refused(err_body: str) -> bool:
    return "content_filter" in err_body or "ResponsibleAIPolicyViolation" in err_body


def chat_json(system: str, user: str, max_tokens: int, budget_s: float, deployment: str | None = None) -> dict:
    """One JSON answer from the model within budget_s seconds. Returns {text, route, runtime, deployment, usage, seconds, tried}."""
    dep = deployment or deployment_default()
    t0 = time.monotonic(); deadline = t0 + float(budget_s)
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}, "max_completion_tokens": int(max_tokens)}
    tried: list[str] = []
    for route in routes():
        left = deadline - time.monotonic()
        if left <= 0.2:
            raise ModelStepError("timeout", f"no time left within {budget_s:g} s", tried)
        try:
            url, headers = _target(route, dep)
            out = post(url, headers, body, timeout=left)
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")[:400]
            except Exception:
                detail = ""
            if _refused(detail):
                raise ModelStepError("refused", f"the model refused the request ({route}, HTTP {e.code}, content filter)", tried + [f"{route}: refused"])
            tried.append(f"{route}: HTTP {e.code}")
            continue
        except (socket.timeout, TimeoutError) as e:
            tried.append(f"{route}: time-out")
            if time.monotonic() >= deadline - 0.2:
                raise ModelStepError("timeout", f"no answer within {budget_s:g} s", tried)
            continue
        except Exception as e:                                          # a network or sign-in failure: the next route, if any
            tried.append(f"{route}: {type(e).__name__}")
            continue
        choice = ((out or {}).get("choices") or [{}])[0]
        text = ((choice.get("message") or {}).get("content") or "").strip()
        if choice.get("finish_reason") == "content_filter":
            raise ModelStepError("refused", f"the model refused the request ({route}, content filter)", tried + [f"{route}: refused"])
        if not text:
            raise ModelStepError("empty", f"the model gave an empty answer ({route}, finish {choice.get('finish_reason')})", tried + [f"{route}: empty"])
        u = (out or {}).get("usage") or {}
        return {"text": text, "route": route, "runtime": f"model:{dep}", "deployment": dep, "seconds": round(time.monotonic() - t0, 2),
                "usage": {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}, "tried": tried + [f"{route}: ok"]}
    raise ModelStepError("timeout" if time.monotonic() >= deadline - 0.2 else "error",
                         "no route answered - " + "; ".join(tried) if tried else "no route answered", tried)
