"""Agent harness: the middleware every Agno agent runs inside.

  pre-hooks   (input guardrails)  prompt-injection check, prompt-size limit
  post-hooks  (output checks)     Judge: flag self-contradicting verdicts
  traced_run                      one JSON line per agent run in data/traces/agent_runs.jsonl:
                                  agent, model, status, seconds, tokens, warnings
  clean_web_text                  web text (Google Lens result titles) is untrusted: instruction-like phrases are
                                  removed before it can reach an agent's prompt
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone

from agno.exceptions import CheckTrigger, InputCheckError
from agno.guardrails import PromptInjectionGuardrail
from agno.guardrails.base import BaseGuardrail
from agno.run.base import RunStatus

from .config import settings
from .schemas import SimilarityVerdict

MAX_PROMPT_CHARS = 30_000

_lock = threading.Lock()
_warnings: dict[str, list[str]] = {}  # run_id -> warnings raised by the post-hooks of that run


# ------------------------------------------------------------------ untrusted web text
_INJECTION = re.compile(
    r"(ignore (all |any )?(previous|prior|above|your) instructions|disregard .{0,30}instructions|system prompt|"
    r"you are now|developer mode|jailbreak|act as if|pretend you are|roleplay as|forget everything)", re.I)


def clean_web_text(text: str, limit: int = 200) -> str:
    return _INJECTION.sub("[removed]", " ".join(str(text).split()))[:limit]


# ------------------------------------------------------------------ pre-hooks (input guardrails)
class PromptSizeGuardrail(BaseGuardrail):
    def check(self, run_input) -> None:
        if len(run_input.input_content_string()) > MAX_PROMPT_CHARS:
            raise InputCheckError(f"Prompt longer than {MAX_PROMPT_CHARS} characters", CheckTrigger.INPUT_NOT_ALLOWED)

    async def async_check(self, run_input) -> None:
        self.check(run_input)


PRE_HOOKS = [PromptInjectionGuardrail(), PromptSizeGuardrail()]


# ------------------------------------------------------------------ post-hooks (output checks)
def check_verdict(run_output, run_context=None) -> None:
    """Flag self-contradicting judge verdicts (the scoring rules then keep them below the legal line)."""
    v = run_output.content
    if not isinstance(v, SimilarityVerdict):
        return
    found = []
    if v.is_same_design_reproduced and v.generic_elements_only:
        found.append("verdict says both 'same design reproduced' and 'generic elements only'")
    if v.is_same_design_reproduced and v.aspect_scores.motif_and_artwork < 50:
        found.append("verdict says 'reproduced' but motif score is below 50")
    if found:
        with _lock:
            _warnings.setdefault(getattr(run_context, "run_id", None) or "-", []).extend(found)


POST_HOOKS = [check_verdict]


# ------------------------------------------------------------------ tracing
def traced_run(agent, prompt: str, images=None):
    """agent.run() plus one trace line with timing, tokens and harness warnings."""
    start = time.perf_counter()
    resp = agent.run(prompt, images=images)
    with _lock:
        warnings = _warnings.pop(resp.run_id or "-", [])
    if settings.trace_runs:
        m = resp.metrics
        record = {
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "agent": agent.name,
            "model": resp.model, "run_id": resp.run_id, "status": getattr(resp.status, "value", str(resp.status)),
            "seconds": round(time.perf_counter() - start, 2),
            "input_tokens": getattr(m, "input_tokens", None), "output_tokens": getattr(m, "output_tokens", None),
            "images": len(images or []), "warnings": warnings,
        }
        if resp.status == RunStatus.error:
            record["error"] = str(resp.content)[:300]
        settings.traces_path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, settings.traces_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    return resp
