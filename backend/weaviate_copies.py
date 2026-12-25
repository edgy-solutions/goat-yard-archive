"""The Weaviate copies the API reads from, in order (ADR-0016, option 1; 0.4.0).

Each copy is a separate, stock install of the upstream Weaviate chart in its own
namespace. The site writes nothing to Weaviate, so copies cannot drift while it
runs; they are levelled from one backup by the operator.

The API uses the first copy that connected. When a call to the active copy fails
because the copy cannot be reached, or does not answer within COPY_DEADLINE_S, the
call is retried once on the next copy, and the switch is logged. The switch is
sticky: later calls go to the new copy until it fails in turn. A call that fails
for any other reason (a bad filter, a missing class) is raised as it is and moves
nothing: the other copy would fail the same way.

Why the API needs its own deadline: the weaviate client (4.18.3) retries a gRPC
UNAVAILABLE by itself, sleeping 1+2+4+8+16+32 s. Measured offline on loopback,
2026-12-22: HTTP up, gRPC refused, one fetch_objects took 63.06 s before raising.

Configuration:
  WEAVIATE_COPIES   JSON list, in order of preference, e.g.
                    [{"name": "b", "url": "http://weaviate.gya-backend.svc.cluster.local:80",
                      "grpc": "weaviate-grpc.gya-backend.svc.cluster.local:50051"}, ...]
                    A malformed value stops start-up with a message; it never falls back.
  unset             one copy from WEAVIATE_URL / WEAVIATE_PORT / WEAVIATE_GRPC_HOST /
                    WEAVIATE_GRPC_PORT, parsed exactly as before 0.4.0.
  WEAVIATE_COPY_DEADLINE_S  per-copy deadline for one call (default 10). PROVISIONAL:
                    to be set from the drill on the test site, not from this file.
"""
import asyncio
import json
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, List, Mapping, Optional
from urllib.parse import urlparse

COPY_DEADLINE_S = float(os.getenv("WEAVIATE_COPY_DEADLINE_S", "10"))


@dataclass(frozen=True)
class CopyAddress:
    name: str
    http_host: str
    http_port: int
    http_secure: bool
    grpc_host: str
    grpc_port: int
    grpc_secure: bool
    local: bool = False


def _legacy_single_copy(env: Mapping[str, str]) -> CopyAddress:
    """One copy from the pre-0.4.0 settings, parsed exactly as gill_search did."""
    weaviate_url = env.get("WEAVIATE_URL", "localhost")
    if weaviate_url == "localhost":
        return CopyAddress("local", "localhost", 8080, False, "localhost", 50051, False, local=True)
    def default_port() -> int:  # read only where the old code read it
        return int(env.get("WEAVIATE_PORT", 80))
    if "://" not in weaviate_url:
        if ":" in weaviate_url:
            http_host = weaviate_url.split(":")[0]
            try:
                http_port = int(weaviate_url.split(":")[-1])
            except ValueError:
                http_port = default_port()
        else:
            http_host, http_port = weaviate_url, default_port()
    else:
        parsed = urlparse(weaviate_url)
        http_host = parsed.hostname
        http_port = parsed.port if parsed.port is not None else default_port()
    secure = weaviate_url.startswith("https")
    return CopyAddress(
        "default", http_host, http_port, secure,
        env.get("WEAVIATE_GRPC_HOST", http_host), int(env.get("WEAVIATE_GRPC_PORT", "50051")), secure)


_COPY_KEYS = {"name", "url", "grpc"}


def _parse_copy(i: int, item: Any) -> CopyAddress:
    where = "WEAVIATE_COPIES[%d]" % i
    if not isinstance(item, dict):
        raise ValueError("%s: each copy must be an object with name, url and grpc" % where)
    unknown = set(item) - _COPY_KEYS
    if unknown:
        raise ValueError("%s: unknown key(s) %s; a copy has only name, url and grpc" % (where, sorted(unknown)))
    for k in sorted(_COPY_KEYS):
        if not isinstance(item.get(k), str) or not item[k].strip():
            raise ValueError("%s: '%s' must be a non-empty string" % (where, k))
    url = item["url"].strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("%s: url must be http://host[:port] or https://host[:port]" % where)
    secure = parsed.scheme == "https"
    http_port = parsed.port if parsed.port is not None else (443 if secure else 80)
    grpc_host, sep, grpc_port = item["grpc"].strip().rpartition(":")
    if not sep or not grpc_host or not grpc_port.isdigit():
        raise ValueError("%s: grpc must be host:port" % where)
    return CopyAddress(item["name"].strip(), parsed.hostname, http_port, secure,
                       grpc_host, int(grpc_port), secure)


def copies_from_env(env: Mapping[str, str]) -> List[CopyAddress]:
    raw = (env.get("WEAVIATE_COPIES") or "").strip()
    if not raw:
        return [_legacy_single_copy(env)]
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError("WEAVIATE_COPIES is not valid JSON: %s" % e.msg) from None
    if not isinstance(items, list) or not items:
        raise ValueError("WEAVIATE_COPIES must be a non-empty JSON list")
    copies = [_parse_copy(i, item) for i, item in enumerate(items)]
    names = [c.name for c in copies]
    if len(set(names)) != len(names):
        raise ValueError("WEAVIATE_COPIES: copy names must be unique, got %s" % names)
    return copies


def _unreachable_types() -> tuple:
    import httpx
    from weaviate import exceptions as wx
    return (TimeoutError, ConnectionError, httpx.TransportError,
            wx.WeaviateConnectionError, wx.WeaviateGRPCUnavailableError, wx.WeaviateTimeoutError,
            wx.WeaviateRetryError, wx.WeaviateClosedClientError, wx.WeaviateStartUpError)


def is_unreachable(exc: BaseException) -> bool:
    """True when the failure says the copy could not be reached or did not answer.

    The client wraps gRPC failures in WeaviateQueryError and keeps the gRPC error
    only as the exception's context, so the chain is walked.
    """
    from grpc import StatusCode
    from grpc.aio import AioRpcError
    types = _unreachable_types()
    seen = set()
    e: Optional[BaseException] = exc
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, types):
            return True
        if isinstance(e, AioRpcError) and e.code() in (StatusCode.UNAVAILABLE, StatusCode.DEADLINE_EXCEEDED):
            return True
        e = e.__cause__ or e.__context__
    return False


class CopySet:
    """Ordered copies, one client each, with one retry on the next copy."""

    def __init__(self, addresses: List[CopyAddress], make_client: Callable[[CopyAddress], Any],
                 deadline_s: float = COPY_DEADLINE_S, log: Callable[[str], None] = print):
        if not addresses:
            raise ValueError("no Weaviate copy configured")
        self.addresses = list(addresses)
        self._make = make_client
        self.deadline_s = deadline_s
        self._log = log
        self._clients: List[Any] = [None] * len(addresses)
        self._connected = [False] * len(addresses)
        self._locks = [asyncio.Lock() for _ in addresses]
        self.active = 0

    async def _ensure(self, i: int) -> Any:
        if self._connected[i]:
            return self._clients[i]
        async with self._locks[i]:
            if not self._connected[i]:
                client = self._make(self.addresses[i])
                self._clients[i] = client
                await asyncio.wait_for(client.connect(), self.deadline_s)
                self._connected[i] = True
        return self._clients[i]

    async def connect(self) -> None:
        """Connect every copy; serve from the first that connected. Raises if none did."""
        async def attempt(i: int) -> Optional[BaseException]:
            try:
                await self._ensure(i)
                return None
            except Exception as e:  # each copy's failure is logged, not hidden
                self._log("[WEAVIATE] copy %s not reachable at start: %s" % (self.addresses[i].name, type(e).__name__))
                return e
        errors = await asyncio.gather(*(attempt(i) for i in range(len(self.addresses))))
        up = [i for i, e in enumerate(errors) if e is None]
        if not up:
            raise errors[-1]
        self.active = up[0]
        self._log("[WEAVIATE] serving from copy %s; copies in order: %s"
                  % (self.addresses[self.active].name, ", ".join(a.name for a in self.addresses)))

    async def run(self, op: Callable[[Any], Awaitable[Any]]) -> Any:
        """Run op(client) on the active copy; on an unreachable copy, once on the next."""
        n = len(self.addresses)
        first = self.active
        order = [first] + ([(first + 1) % n] if n > 1 else [])
        for attempt, i in enumerate(order):
            try:
                client = await self._ensure(i)
                return await asyncio.wait_for(op(client), self.deadline_s)
            except Exception as e:
                if attempt == len(order) - 1 or not is_unreachable(e):
                    raise
                nxt = order[attempt + 1]
                if self.active == i:
                    self.active = nxt
                self._log("[WEAVIATE] copy %s unreachable (%s); retrying on copy %s"
                          % (self.addresses[i].name, type(e).__name__, self.addresses[nxt].name))
        raise AssertionError("unreachable")  # the loop always returns or raises

    def connected_clients(self) -> List[tuple]:
        """(address, client) for every copy connected now, in order."""
        return [(self.addresses[i], self._clients[i])
                for i in range(len(self.addresses)) if self._connected[i]]

    async def close(self) -> None:
        for i, c in enumerate(self._clients):
            if c is not None:
                try:
                    await c.close()
                except Exception as e:
                    self._log("[WEAVIATE] closing copy %s: %s" % (self.addresses[i].name, type(e).__name__))


class _Namespace:
    def __init__(self, copies: CopySet, collection: str, ns: str):
        self._copies, self._collection, self._ns = copies, collection, ns

    def __getattr__(self, method: str):
        if method.startswith("_"):
            raise AttributeError(method)
        collection, ns, copies = self._collection, self._ns, self._copies

        async def call(*args, **kwargs):
            return await copies.run(
                lambda client: getattr(getattr(client.collections.get(collection), ns), method)(*args, **kwargs))
        return call


class CollectionOnCopies:
    """Stands where a collection handle stood: .query.X(...) and .aggregate.X(...) go through the copies."""

    def __init__(self, copies: CopySet, name: str):
        self.name = name
        self.query = _Namespace(copies, name, "query")
        self.aggregate = _Namespace(copies, name, "aggregate")


def make_async_client(address: CopyAddress, headers: Mapping[str, str]):
    import weaviate
    if address.local:
        return weaviate.use_async_with_local(headers=dict(headers))
    return weaviate.use_async_with_custom(
        http_host=address.http_host, http_port=address.http_port, http_secure=address.http_secure,
        grpc_host=address.grpc_host, grpc_port=address.grpc_port, grpc_secure=address.grpc_secure,
        headers=dict(headers), skip_init_checks=True)
