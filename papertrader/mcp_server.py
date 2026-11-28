"""Optional stdio MCP tools. All account operations use the existing HTTP owner."""
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def request(path, data=None):
    base = os.getenv("PAPERTRADER_URL", "http://127.0.0.1:8322").rstrip("/")
    parsed = urlparse(base)
    local = parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
    remote_allowed = os.getenv("PAPERTRADER_ALLOW_REMOTE_ACCOUNT", "").lower() in ("1", "true", "yes")
    secure_remote = parsed.scheme == "https" and not parsed.username and parsed.path in ("", "/")
    explicit_container = remote_allowed and parsed.scheme == "http" and not parsed.username and parsed.path in ("", "/")
    if not (local or secure_remote or explicit_container):
        raise ValueError("Use localhost, HTTPS, or explicitly allow an internal HTTP account URL")
    token = os.getenv("PAPERTRADER_TOKEN", "")
    if not token:
        raise ValueError("Set PAPERTRADER_TOKEN from the account service startup output")
    req = Request(base + path, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                  data=json.dumps(data).encode() if data is not None else None)
    try:
        with urlopen(req, timeout=45) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(json.load(exc).get("error", "Account request rejected")) from None


def create_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        raise SystemExit("Install the optional MCP extra with Python 3.11+: pip install '.[mcp]'")
    server = FastMCP("papertrader")

    @server.tool()
    def account_state() -> dict:
        """Read your paper account, data freshness, positions and verified learning."""
        return request("/api/state")

    @server.tool()
    def decision_context() -> dict:
        """Get today's persistent task and authorized opportunities. The daily window must be open."""
        return request("/api/context")

    @server.tool()
    def submit_decision(task_id: str, action: str, code: str, weight: float, reason: str) -> dict:
        """Submit buy/sell/hold once for a task. Repeat an identical proposal safely after disconnect."""
        return request("/api/submit", {"task_id": task_id, "proposal": {
            "action": action, "code": code, "weight": weight, "reason": reason}})

    @server.tool()
    def events_since(cursor: int = 0) -> dict:
        """Read finalized decisions and settlement feedback. Acknowledge each ID only after memory storage."""
        return request("/api/events?since=" + str(cursor))

    @server.tool()
    def record_commitment(code: str, quote: str, through: str = "") -> dict:
        """Explicitly promise to wait on a watched symbol. Dates use YYYY-MM-DD."""
        return request("/api/commitment", {"code": code, "quote": quote, "through": through or None})

    @server.tool()
    def revise_commitment(commitment_id: int, reason: str) -> dict:
        """Keep the original promise and record an explicit reason for revising it."""
        return request("/api/revise", {"id": commitment_id, "reason": reason})

    @server.tool()
    def submit_observation(text: str, source: str) -> dict:
        """Share sourced background, remembered only from the receipt time. Never overrides trading gates."""
        return request("/api/observation", {"text": text, "source": source})

    @server.tool()
    def recheck_decision(decision_id: int, ignore_commitment: bool = False) -> dict:
        """Recheck a recorded gate snapshot. This does not simulate hypothetical profit."""
        return request("/api/recheck", {"decision_id": decision_id, "ignore_commitment": ignore_commitment})

    return server


def run():
    create_server().run(transport="stdio")


def _bearer_authorized(headers, token):
    import hmac
    return bool(token) and hmac.compare_digest(headers.get("authorization", ""), "Bearer " + token)


def create_remote_app():
    """Create a bearer-protected Streamable HTTP MCP ASGI application."""
    token = os.getenv("PAPERTRADER_MCP_TOKEN", os.getenv("PAPERTRADER_TOKEN", "")).strip()
    if len(token) < 32:
        raise ValueError("Set PAPERTRADER_MCP_TOKEN to at least 32 characters")
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    app = create_server().streamable_http_app()

    class BearerAuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if not _bearer_authorized(request.headers, token):
                return JSONResponse({"error": "Bearer token required"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await call_next(request)

    app.add_middleware(BearerAuthMiddleware)
    return app


def run_remote(host="127.0.0.1", port=8000):
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("Install the optional MCP extra with Python 3.11+: pip install '.[mcp]'")
    uvicorn.run(create_remote_app(), host=host, port=port, proxy_headers=True,
                forwarded_allow_ips=os.getenv("PAPERTRADER_FORWARDED_ALLOW_IPS", "127.0.0.1"))
