"""The benchmark referee: whose feedback function scores each guess.

The design calls for A's `feedback` (an end-to-end cross-check between the partners'
implementations). Until A's rules engine exists, `--referee b` uses B's `feedback_b`.

The resolved referee is recorded in each result's `meta`, deliberately outside the hashed
results: when A's function arrives, a correct one must reproduce the committed hash exactly.

A's function is located by WORDLE_FEEDBACK="module:function" (default below).
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable

from bot.patterns import feedback_b

DEFAULT_PARTNER = "game.rules:feedback"

Feedback = Callable[[str, str], int]


def partner_spec() -> str:
    return os.environ.get("WORDLE_FEEDBACK", DEFAULT_PARTNER)


def load_partner() -> Feedback:
    spec = partner_spec()
    module, _, name = spec.partition(":")
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as e:
        raise RuntimeError(
            f"A's feedback function {spec!r} is not importable ({e}). "
            "Set WORDLE_FEEDBACK=module:function, or use --referee b during development."
        ) from None


def resolve(name: str) -> tuple[str, Feedback]:
    """'partner' | 'b' -> (label recorded in results, function)."""
    if name == "partner":
        return f"partner:{partner_spec()}", load_partner()
    if name == "b":
        return "b:bot.patterns.feedback_b", feedback_b
    raise ValueError(f"unknown referee {name!r}")
