"""The user id a Langfuse trace carries. No visitor address, ever (0.3.5-rc2).

Until rc2 an anonymous visitor's trace carried user_id "anon-<the visitor's IP
address>", sent to the hosted Langfuse service on every search that reached
generation. Ruling 20261221h: rc2 sends no visitor address; a keyed hash follows
in 0.4.0.

IMMUNE BY CONSTRUCTION, not by a filter. This function is never given the
request, so it cannot read a header or a client address and pass it on. A
signed-in visitor's trace carries their sign-in id, as before; every anonymous
visitor's trace carries the one literal ANON_USER_ID.

DOES NOT SOLVE
--------------
- Anonymous visitors are no longer told apart in Langfuse: every anonymous trace
  shares one user id until the 0.4.0 keyed hash.
- The traces already in Langfuse keep the addresses they were sent with. Removing
  them is a separate, deliberate step.
- The question text a visitor types still goes to Langfuse as the trace input.
  That is unchanged.
"""

ANON_USER_ID = "anon"


def langfuse_user_id(signed_in_user_id):
    """The signed-in visitor's id if there is one, else ANON_USER_ID."""
    return signed_in_user_id if signed_in_user_id else ANON_USER_ID
