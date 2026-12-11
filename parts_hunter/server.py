"""The Parts Hunter connector: a read-only MCP server that lets a Claude
Project ask "which cars in this yard could donate this part?".

It lives at https://yard-watch.com/mcp, next to the website, and exposes
exactly three tools: list_yards, search_inventory and get_vehicle. Every
request needs the API key (MCP_API_KEY) as "Authorization: Bearer <key>".
"""

import hashlib
import hmac
import json
import logging
import os
import sys
import time
from collections import deque
from typing import Optional

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from parts_hunter import inventory

log = logging.getLogger("parts_hunter")
if not log.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[parts-hunter] %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

# The SDK logs several lines per request; our own one-line log is enough.
logging.getLogger("mcp").setLevel(logging.WARNING)

MCP_PATH = "/mcp"
RATE_LIMIT_REQUESTS = 120  # per client, per window
RATE_LIMIT_WINDOW_SECONDS = 60

INSTRUCTIONS = """\
Yard Watch tracks the cars currently set out in self-serve junkyards in Idaho \
(5 Jalopy Jungle locations and Trusty Pick-A-Part in Caldwell).

What the data can and can't tell you:
- Each car has year, make, model, row and the date Yard Watch first saw it \
(first_seen). There is no VIN, trim or engine code, so you can't confirm which \
engine a specific car has.
- first_seen runs about a day behind the yard: cars are entered at night and the \
yard's site updates the next morning, so a fresh car may already be partly picked.
- Tracking started July 18, 2026. first_seen is accurate from late July on.
- The full inventory is re-checked daily and cars that leave are removed, so \
results are cars on the lot now. Cars usually rotate out after about 90 days.
- Every result includes last_scrape_at / scrape_age_hours. Warn the user when \
the data is more than a day old.

Typical flow: list_yards once to get yard ids, then one search_inventory call \
with every donor year/make/model range for that yard (up to 25).
"""


class VehicleRange(BaseModel):
    make: str = Field(description="Make, e.g. 'Honda', 'Chevy', 'VW'. Case and punctuation don't matter.")
    model: str = Field(
        default="",
        description="Model, e.g. 'CR-V', 'crv', 'Civic'. Leave empty to match every model of the make.",
    )
    year_min: Optional[int] = Field(default=None, description="First model year, inclusive. Empty = no lower limit.")
    year_max: Optional[int] = Field(default=None, description="Last model year, inclusive. Empty = no upper limit.")


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

mcp_server = MCPServer(
    name="yard-watch",
    title="Yard Watch",
    instructions=INSTRUCTIONS,
    version="1.0.0",
)


def _run(tool, details, fn):
    """Run a tool body, log the call, and turn our own input errors into
    messages Claude can read and act on."""
    started = time.perf_counter()
    try:
        result = fn()
    except inventory.InventoryError as error:
        log.info("%s %s -> error: %s (%.0f ms)", tool, details, error, (time.perf_counter() - started) * 1000)
        raise ToolError(str(error)) from error
    except Exception:
        log.exception("%s %s -> crashed", tool, details)
        raise
    if "yards" in result:
        count = len(result["yards"])
    else:
        count = result.get("count", int(bool(result.get("found"))))
    log.info("%s %s -> %s result(s) (%.0f ms)", tool, details, count, (time.perf_counter() - started) * 1000)
    return compact(result)


RESULT_COLUMNS = ["vehicle_id", "year", "make", "model", "row", "first_seen", "days_out", "entries"]


def compact(result):
    """Tight JSON for Claude to read: no indentation, and search results as
    one short array per car under a single column header."""
    if isinstance(result.get("results"), list):
        result = dict(result)
        result["columns"] = RESULT_COLUMNS
        result["results"] = [[car[column] for column in RESULT_COLUMNS] for car in result["results"]]
    return json.dumps(result, separators=(",", ":"))


@mcp_server.tool(
    title="List yards",
    annotations=READ_ONLY,
    structured_output=False,
    description=(
        "List every junkyard Yard Watch tracks: yard_id (pass this to search_inventory), name, city, "
        "chain, cars_on_lot, and last_scrape_at (when the yard's inventory was last checked) with "
        "scrape_age_hours. Call this first if you don't know the yard_id."
    ),
)
def list_yards() -> str:
    return _run("list_yards", "", inventory.list_yards)


@mcp_server.tool(
    title="Search yard inventory",
    annotations=READ_ONLY,
    structured_output=False,
    description=(
        "Find cars on the lot at one yard that match a batch of donor vehicles. Pass every "
        "year/make/model range from your interchange research in ONE call (up to 25). Make and "
        "model matching ignores case and punctuation ('crv', 'CR-V' and 'Cr-v' are the same). "
        "Returns results sorted by row, one array per car in the order given by 'columns': "
        "vehicle_id, year, make, model, row, first_seen (the date Yard Watch first saw it, about a day "
        "behind the yard), days_out, and entries (which of your input ranges it matched, numbered "
        "from 1). Also returns an entries summary "
        "with the match count per input range, plus did_you_mean when a make or model name matched "
        "nothing, and also_stored_as when the yard lists related model names (e.g. 'SILVERADO 1500'). "
        "Use set_after (YYYY-MM-DD) to only get cars first seen on or after that date. "
        "Check scrape_age_hours: over 24 means the data is stale."
    ),
)
def search_inventory(
    yard_id: str = Field(description="Yard id from list_yards, e.g. 'jj-boise'."),
    vehicles: list[VehicleRange] = Field(description="Donor vehicles to look for, 1 to 25 ranges."),
    set_after: Optional[str] = Field(default=None, description="Optional date YYYY-MM-DD: only cars first seen on or after it."),
) -> str:
    ranges = [vehicle.model_dump() for vehicle in vehicles]
    details = f"yard={yard_id} ranges={len(ranges)}" + (f" set_after={set_after}" if set_after else "")
    return _run("search_inventory", details, lambda: inventory.search_inventory(yard_id, ranges, set_after))


@mcp_server.tool(
    title="Get vehicle",
    annotations=READ_ONLY,
    structured_output=False,
    description=(
        "Get the full stored record for one car by vehicle_id (from search_inventory): year, make, "
        "model, row, yard, first_seen date, days_out, and missed_checks (how many recent inventory "
        "checks didn't list it; above 0 means it may be about to leave). found=false means it has "
        "left the yard."
    ),
)
def get_vehicle(vehicle_id: int = Field(description="vehicle_id from search_inventory.")) -> str:
    return _run("get_vehicle", f"id={vehicle_id}", lambda: inventory.get_vehicle(vehicle_id))


def build_mcp_app():
    """The SDK's Streamable HTTP app. Stateless JSON mode: each request is
    independent, which suits a read-only lookup service."""
    return mcp_server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        # Host checks are meant for servers bound to localhost. This one is
        # public and protected by the API key instead.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


class RateLimiter:
    """Allow up to `limit` requests per `window` seconds for each client.
    Kept in memory: the site runs as a single process."""

    def __init__(self, limit=RATE_LIMIT_REQUESTS, window=RATE_LIMIT_WINDOW_SECONDS):
        self.limit = limit
        self.window = window
        self.hits = {}

    def allow(self, client):
        now = time.monotonic()
        hits = self.hits.setdefault(client, deque())
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        if len(self.hits) > 1000:  # forget idle clients so this can't grow forever
            for key in [key for key, value in self.hits.items() if not value or now - value[-1] > self.window]:
                del self.hits[key]
        return True


async def _send_json(send, status, payload, headers=()):
    body = json.dumps(payload).encode()
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *headers],
    })
    await send({"type": "http.response.body", "body": body})


class GuardedMCP:
    """Wraps the MCP app: checks the API key, rate limits each client and
    logs every request."""

    def __init__(self, app, api_key=None, limiter=None):
        self.app = app
        self.api_key = api_key
        self.limiter = limiter or RateLimiter()

    def _configured_key(self):
        return self.api_key if self.api_key is not None else os.getenv("MCP_API_KEY", "")

    async def __call__(self, scope, receive, send):
        started = time.perf_counter()
        client_ip = (scope.get("client") or ("?", 0))[0]
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"").decode("latin-1")
        token = auth[7:].strip() if auth[:7].lower() == "bearer " else ""

        status_holder = {"status": None}

        async def logged_send(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
            await send(message)

        expected = self._configured_key()
        token_id = hashlib.sha256(token.encode()).hexdigest()[:8] if token else "none"
        authorized = bool(expected and token and hmac.compare_digest(token.encode(), expected.encode()))
        # A good key gets its own allowance; anything else is limited by
        # address, so guessing keys from one place gets cut off quickly.
        client = f"key:{token_id}" if authorized else f"ip:{client_ip}"

        if not self.limiter.allow(client):
            await _send_json(logged_send, 429, {"error": "Too many requests. Slow down and try again in a minute."},
                             [(b"retry-after", str(RATE_LIMIT_WINDOW_SECONDS).encode())])
        elif not expected:
            await _send_json(logged_send, 503, {"error": "The Yard Watch connector isn't switched on (MCP_API_KEY is not set)."})
        elif not authorized:
            await _send_json(logged_send, 401, {"error": "Missing or wrong API key."},
                             [(b"www-authenticate", b'Bearer realm="yard-watch"')])
        elif scope.get("method") == "GET":
            # No server-to-client event stream here: every answer comes back
            # on the POST that asked for it. The MCP spec says to reply 405.
            await _send_json(logged_send, 405, {"error": "Use POST."}, [(b"allow", b"POST, DELETE")])
        else:
            await self.app(scope, receive, logged_send)

        log.info("%s %s from %s key=%s -> %s (%.0f ms)", scope.get("method"), scope.get("path"), client_ip,
                 token_id, status_holder["status"], (time.perf_counter() - started) * 1000)


def build_asgi_app(flask_app):
    """One app for the whole site: /mcp goes to the connector, everything
    else goes to the Flask website."""
    from a2wsgi import WSGIMiddleware

    mcp_app = build_mcp_app()
    guarded = GuardedMCP(mcp_app)
    website = WSGIMiddleware(flask_app)

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            # Starts and stops the MCP session manager with the server.
            await mcp_app(scope, receive, send)
        elif scope["type"] == "http" and scope["path"].rstrip("/") == MCP_PATH:
            await guarded(dict(scope, path=MCP_PATH), receive, send)
        elif scope["type"] == "http":
            await website(scope, receive, send)
        else:  # websockets etc.: not used by this site
            await send({"type": "websocket.close", "code": 1000})

    return app
