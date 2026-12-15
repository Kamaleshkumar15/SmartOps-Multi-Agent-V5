"""The only AI-capable specialist. It cannot access a repository or send mail."""
from copy import deepcopy
from collections import Counter
from dataclasses import replace
from typing import Callable
from config import Settings
from ai_writer import write_email

class CommunicationAgent:
    """Return validated rendered wording, never recipients, decisions or tools."""
    def __init__(self, writer: Callable = write_email):
        self.writer = writer
        self.profile_counts = Counter()

    def __call__(self, kind: str, context: dict, cfg: Settings) -> dict:
        # The specialist receives an isolated, derived message context, not a live
        # Task_Tracker row or repository. Disabled AI always takes the local path.
        original = deepcopy(context)
        if cfg.ai_enabled:
            try:
                result = self.writer(kind, deepcopy(original), cfg)
                allowed = {"subject", "body_text", "body_html", "generated_by"}
                if (not isinstance(result, dict) or set(result) != allowed
                    or result["generated_by"] not in {"AI", "TEMPLATE"}
                    or any(not isinstance(result[k], str) or not result[k].strip() for k in allowed)
                    or "\r" in result["subject"] or "\n" in result["subject"]
                    or len(result["subject"]) > 100
                    or len(result["body_text"]) > 100_000 or len(result["body_html"]) > 150_000):
                    raise ValueError("Invalid communication result")
                self.profile_counts[(kind,result["generated_by"])] += 1
                return result
            except Exception:
                # External failures are wording failures, not workflow failures.
                pass
        result = write_email(kind, original, replace(cfg, ai_enabled=False))
        self.profile_counts[(kind,"TEMPLATE")] += 1
        return result
