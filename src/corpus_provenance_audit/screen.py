"""Optional paper-screening mode through OpenRouter.

Safe by default:
- dry run unless --run is given
- reads the key from the environment, never prints or logs it
- hard USD cap, checked before every call
- asks OpenRouter not to log or train on the prompt (data_collection = deny)
- refuses private-looking paths and needs --confirm-public to send anything
- cache by hash, so a rerun does not pay twice
- the meter log holds numbers only, never prompt text
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

URL = "https://openrouter.ai/api/v1/chat/completions"
KEY_ENV = "OPENROUTER_API_KEY"
PROMPT_VERSION = "screen-v1"

# Default model and prices (USD per 1M tokens). Prices change. Set your own in the config.
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
DEFAULT_PRICE_IN = 0.051
DEFAULT_PRICE_OUT = 0.567
DEFAULT_MAX_OUTPUT_TOKENS = 1500

import re

# Names that mark private files. Never overridable.
REFUSE_MARKERS = ("private", "secret", ".env", "credential", "password", "token", ".pem", "id_rsa")
# Names of credentialed clinical or speech datasets. Their records must not go to an outside model.
# A public paper ABOUT one of these can be allowed by name with --allow-name-marker.
CREDENTIALED_MARKERS = ("mimic", "i2b2", "n2c2", "physionet", "aphasiabank", "talkbank")
AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
TEXT_SUFFIXES = {".txt", ".md", ".json", ".jsonl", ".csv", ".tsv"}

DEFAULT_BRIEF = """You are screening a public text for provenance risk.
Provenance risk means a claim rests on a source in a way that cannot be checked:
a citation to a whole volume with no page, a short cite with no locator,
a digital copy treated as if it were the checked original, an identifier in a
different form from the source, a license label looser than the source allows,
or use in medical, safety or other critical work with no source check.
Flag only what the text supports. Do not guess. Quote briefly.
Return one JSON object and nothing else, with this shape:
{"work": {"title": "", "authors": "", "year": null},
 "flags": [{"locus": "", "reference": "", "claim": "",
   "dependency_type": "volume_only_cite | short_cite | corpus_as_source | id_form_mismatch | page_not_given | licence_drift | medical_or_critical_use | other",
   "risk_level": "low | medium | high", "evidence_quote": "", "confidence": 0.0}],
 "no_flag_reason": ""}
"""


class SpendCapReached(Exception):
    pass


@dataclass
class ScreenSettings:
    model: str = DEFAULT_MODEL
    price_in: float = DEFAULT_PRICE_IN
    price_out: float = DEFAULT_PRICE_OUT
    max_usd: float = 15.0
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    max_chars: int = 80000
    run: bool = False
    confirm_public: bool = False
    cache_dir: Path = Path("screen-cache")
    log_dir: Path = Path("screen-logs")
    brief: str = DEFAULT_BRIEF
    priority_terms: tuple[str, ...] = ()
    # Optional per-tier caps in USD, for example {0: 5.0}. A folder named tier0, tier1 ... sets the tier.
    # Tiers run in order. The overall max_usd still applies.
    tier_caps: dict[int, float] = None  # type: ignore[assignment]
    allow_name_markers: tuple[str, ...] = ()


def path_is_allowed(path: Path, allow_name_markers: tuple[str, ...] = ()) -> bool:
    low = str(path).lower()
    if path.suffix.lower() in AUDIO_SUFFIXES:
        return False
    if any(m in low for m in REFUSE_MARKERS):
        return False
    allowed = {m.lower() for m in allow_name_markers}
    return not any(m in low for m in CREDENTIALED_MARKERS if m not in allowed)


def tier_of(path: Path) -> int:
    for part in path.parts:
        m = re.fullmatch(r"tier(\d+)", part.lower())
        if m:
            return int(m.group(1))
    return 9


def est_tokens(text: str) -> int:
    return max(1, len(text) // 3)


def est_cost(prompt: str, s: ScreenSettings) -> float:
    return (est_tokens(prompt) * s.price_in + s.max_output_tokens * s.price_out) / 1_000_000


def priority_rank(text: str, terms: tuple[str, ...]) -> int:
    """0 if the text mentions a priority term (for example clinical or medical), else 1."""
    low = text.casefold()
    return 0 if any(t.casefold() in low for t in terms) else 1


def redact(msg: str, key: str) -> str:
    return msg.replace(key, "[redacted]") if key else msg


def http_post(body: dict, key: str, timeout: int = 120) -> dict:
    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec - fixed https URL
        return json.loads(resp.read().decode("utf-8"))


def build_body(s: ScreenSettings, text: str) -> dict:
    return {
        "model": s.model,
        "temperature": 0,
        "seed": 7,
        "max_tokens": s.max_output_tokens,
        "response_format": {"type": "json_object"},
        # Ask OpenRouter to use only providers that do not store or train on prompts.
        "provider": {"data_collection": "deny"},
        "messages": [
            {"role": "system", "content": s.brief},
            {"role": "user", "content": "TEXT:\n" + text},
        ],
    }


def gather(paths: list[Path], s: ScreenSettings) -> tuple[list[tuple[Path, str]], list[str]]:
    """Return (path, text) pairs in run order, and the names refused."""
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files += sorted(x for x in p.rglob("*") if x.is_file() and x.suffix.lower() in TEXT_SUFFIXES)
        elif p.is_file():
            files.append(p)
    ok: list[tuple[Path, str]] = []
    refused: list[str] = []
    for f in files:
        if not path_is_allowed(f, s.allow_name_markers):
            refused.append(f.name)
            continue
        ok.append((f, f.read_text(encoding="utf-8", errors="replace")[: s.max_chars]))
    ok.sort(key=lambda it: (tier_of(it[0]), priority_rank(it[1], s.priority_terms), str(it[0])))
    return ok, refused


def screen(paths: list[Path], s: ScreenSettings, post: Callable[[dict, str], dict] = http_post, say: Callable[[str], None] = print) -> dict:
    items, refused = gather(paths, s)
    for name in refused:
        say(f"REFUSED private-looking path: {name}")
    spent = 0.0
    planned = 0.0
    by_tier: dict[int, float] = {}
    caps = s.tier_caps or {}
    results = []
    key = os.environ.get(KEY_ENV, "")
    live = s.run
    if live and not s.confirm_public:
        raise SystemExit("Live run needs --confirm-public. Only send public texts.")
    if live and not key:
        raise SystemExit(f"{KEY_ENV} is not set. Set it in your shell. It is never printed.")
    s.cache_dir.mkdir(parents=True, exist_ok=True) if live else None
    s.log_dir.mkdir(parents=True, exist_ok=True) if live else None
    stopped = False
    worst_actual = 0.0  # a call never counts as cheaper than the dearest one seen so far
    for path, text in items:
        prompt = s.brief + text
        cost = max(est_cost(prompt, s), worst_actual)
        prio = priority_rank(text, s.priority_terms)
        tier = tier_of(path)
        if spent + planned + cost > s.max_usd:
            say(f"STOP: next call would pass the ${s.max_usd:.2f} cap. No further calls.")
            stopped = True
            break
        if tier in caps and by_tier.get(tier, 0.0) + cost > caps[tier]:
            say(f"SKIP {path.name}: tier {tier} would pass its ${caps[tier]:.2f} sub-cap.")
            results.append({"file": path.name, "tier": tier, "skipped": "tier_cap"})
            continue
        ck = hashlib.sha256((s.model + PROMPT_VERSION + hashlib.sha256(prompt.encode()).hexdigest()).encode()).hexdigest()
        cache_file = s.cache_dir / f"{ck}.json"
        if not live:
            planned += cost
            by_tier[tier] = by_tier.get(tier, 0.0) + cost
            say(f"DRY RUN  {path.name}  priority={prio}  est ${cost:.4f}  model={s.model}")
            results.append({"file": path.name, "priority": prio, "est_usd": round(cost, 6), "sent": False})
            continue
        if cache_file.exists():
            results.append({"file": path.name, "priority": prio, "cached": True, "result": json.loads(cache_file.read_text())})
            continue
        try:
            resp = post(build_body(s, text), key)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            say(redact(f"ERROR {path.name}: {exc}", key))
            results.append({"file": path.name, "priority": prio, "error": True})
            continue
        usage = resp.get("usage", {}) or {}
        actual = usage.get("cost")
        if actual is None:
            actual = (usage.get("prompt_tokens", 0) * s.price_in + usage.get("completion_tokens", 0) * s.price_out) / 1_000_000
        spent += float(actual)
        by_tier[tier] = by_tier.get(tier, 0.0) + float(actual)
        worst_actual = max(worst_actual, float(actual))
        try:
            content = resp["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, ValueError, TypeError):
            parsed = {"parse_error": True}
        cache_file.write_text(json.dumps(parsed), encoding="utf-8")
        with (s.log_dir / "meter.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"file": path.name, "model": s.model, "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"), "usd": round(float(actual), 6)}) + "\n")
        results.append({"file": path.name, "priority": prio, "result": parsed})
        say(f"done {path.name} priority={prio} spent so far ${spent:.4f} of ${s.max_usd:.2f}")
    summary = {"mode": "run" if live else "dry-run", "files": len(items), "refused": len(refused), "spent_usd": round(spent, 6), "planned_usd": round(planned, 6), "cap_usd": s.max_usd, "stopped_at_cap": stopped}
    return {"summary": summary, "results": results}
