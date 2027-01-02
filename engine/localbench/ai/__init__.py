"""Local AI layer (Phase 3): an OpenAI-compatible connector to a model running on this machine, and the
evidence-locked "Neden?" explainer built on top of it.

Two rules hold this layer together and both are enforced in code, not in a prompt:

* **Loopback only.** ``connector`` refuses any endpoint that is not 127.0.0.1 / localhost / ::1 and disables the
  system proxy, so a sequence cannot leave this machine and no paid or remote API can be reached by
  configuration mistake (``connector.LoopbackOnly``).
* **Evidence lock.** ``why`` sends the tool's own evidence card and nothing else, and every sentence that comes
  back is re-checked against that card: a sentence without a citation, or with a number the card does not
  contain, is dropped before the interface ever sees it (``why.check``).

``router`` (phase 3.5) extends the same idea to the other direction of the conversation: the model may only
pick *which* tool runs, never what goes into it. ``router.validate`` rejects the answer server-side, and
``router.route_by_rule`` answers without a model at all, so the feature keeps working when no model is
installed.
"""
from __future__ import annotations

from . import connector, router, why  # noqa: F401

__all__ = ["connector", "router", "why"]
