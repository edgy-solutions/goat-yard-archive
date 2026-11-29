"""Re-export of `pipeline/common/endpoint_guard.py`. This file holds no rule and no table of its own.

Chris's ruling, 2026-11-28: one endpoint guard, in `pipeline/common/`. The refusals, the allow-list and
the messages live there. This module keeps the names `pipeline/reextract/` already imports, so the call
sites do not change. Do not add a check here: a second implementation is the state the ruling ended.

Born-tests: `test_endpoint_guard.py` here (the names are the same objects, and the scripts call them) and
`pipeline/common/test_endpoint_guard.py` (the rule itself)."""
import os
import sys

# pipeline/ goes on the path for `common`. Not `pipeline.common`: pipeline/__init__.py imports
# dagster_slack, which is not in the venv.
_PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PIPELINE not in sys.path:
    sys.path.append(_PIPELINE)

from common.endpoint_guard import (  # noqa: E402,F401
    ALLOWED_ENDPOINTS,
    CLOSED_ENDPOINTS,
    ENDPOINTS_BY_ID,
    RESERVED,
    ClosedEndpointError,
    EndpointError,
    EndpointMissing,
    EndpointRefused,
    MissingEndpointError,
    RefusedDestinationError,
    UnassignedEndpointError,
    UnresolvableEndpointError,
    host_ip,
    resolve_host,
    resolve_ollama_bare_host,
    set_resolver,
)
