"""The user id a Langfuse trace carries. No visitor address, ever.

History:
- Until 0.3.5-rc2 an anonymous visitor's trace carried user_id "anon-<the visitor's IP
  address>", sent to the hosted Langfuse service on every search that reached
  generation.
- rc2 (ruling 20261221h) sent the one literal "anon" for every anonymous visitor.
- 0.4.0 (rulings 20261221h and 20261221j) sends a keyed hash. Anonymous visitors can
  be told apart again, but their addresses cannot be recovered without the key.

IMMUNE BY CONSTRUCTION, not by a filter:
- `anon_visitor_id` is the only function here that is given an address. It returns
  either ANON_USER_ID or "anon-" followed by 16 hex digits of
  HMAC-SHA256(key, address). Neither can contain the address.
- `langfuse_user_id` is never given the request or an address. It is given only
  the sign-in id and the value `anon_visitor_id` returned.
- main.py's middleware stores that value on request.state, and the search handler
  reads it from there. The search handler itself reads no address. Both of these
  are checked on main.py's syntax tree by test_trace_identity.py.

THE KEY:
- It is read from the setting LANGFUSE_USER_ID_KEY, which the chart takes from a
  Secret that Chris creates and rotates.
- A key shorter than MIN_KEY_BYTES counts as no key.
- With no key, every anonymous trace carries ANON_USER_ID, exactly as in rc2, and
  main.py prints one line at start-up saying so. That line names the setting and
  its state, never the key.

Why a keyed hash and not a plain one: there are only 2**32 IPv4 addresses, so a
plain hash of one can be reversed by trying them all. An HMAC cannot be reversed
without the key.

DOES NOT SOLVE
--------------
- Rotating the key splits a visitor's traces into before and after. That is
  intended: the separation lasts only one key period.
- Changing the key in the Secret does not restart the API. The new key is read only
  after the pod restarts, and restarting it is Chris's step.
- The traces already in Langfuse keep the addresses they were sent with before rc2.
  Removing them is a separate, deliberate step.
- The question text a visitor types still goes to Langfuse as the trace input.
  That is unchanged.
- Visitors behind one shared address (one office, one carrier NAT) share one id.
"""
import hashlib
import hmac

ANON_USER_ID = "anon"
KEY_SETTING = "LANGFUSE_USER_ID_KEY"
MIN_KEY_BYTES = 32
TAG_HEX = 16


def key_state(environ):
    """'set', 'short' or 'unset'. Never the key itself."""
    raw = environ.get(KEY_SETTING, "")
    if not raw:
        return "unset"
    return "set" if len(raw.encode("utf-8")) >= MIN_KEY_BYTES else "short"


def load_key(environ):
    """The key as bytes when key_state(environ) is 'set', else None."""
    if key_state(environ) != "set":
        return None
    return environ[KEY_SETTING].encode("utf-8")


def anon_visitor_id(address, key):
    """'anon-' plus 16 hex digits of HMAC-SHA256(key, address).

    Returns ANON_USER_ID when there is no key or no address."""
    if key is None or not address:
        return ANON_USER_ID
    return "anon-" + hmac.new(key, address.encode("utf-8"), hashlib.sha256).hexdigest()[:TAG_HEX]


def langfuse_user_id(signed_in_user_id, anon_id=ANON_USER_ID):
    """The signed-in visitor's id if there is one, else anon_id (anon_visitor_id's value)."""
    return signed_in_user_id if signed_in_user_id else anon_id
