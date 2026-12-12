"""Privacy-safe usage counter for the agent.

Stores, per UTC day: how many questions were answered, how many distinct senders asked, and
how many questions had each intent. It never stores message text, counties or raw sender
addresses: senders are kept as salted SHA-256 hashes (the random salt lives next to the counts
and never leaves the machine), so "distinct senders" can be counted without keeping who they are.

  python -m aid_atlas.cli --usage     # or: make usage
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class UsageCounter:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data = self._read()

    # -- recording ------------------------------------------------------------------

    def record(self, sender: str, intent: str, *, now: datetime | None = None) -> None:
        day = (now or datetime.now(timezone.utc)).date().isoformat()
        with self._lock:
            who = self._hash(sender)
            days = self._data.setdefault("days", {})
            d = days.setdefault(day, {"questions": 0, "senders": [], "intents": {}})
            d["questions"] += 1
            if who not in d["senders"]:
                d["senders"].append(who)
            d["intents"][intent] = d["intents"].get(intent, 0) + 1
            everyone = self._data.setdefault("all_senders", [])
            if who not in everyone:
                everyone.append(who)
            self._write()

    # -- reporting ------------------------------------------------------------------

    def summary(self) -> dict[str, Any]:
        with self._lock:
            days = self._data.get("days", {})
            intents: Counter[str] = Counter()
            for d in days.values():
                intents.update(d["intents"])
            return {
                "questions": sum(d["questions"] for d in days.values()),
                "distinct_senders": len(self._data.get("all_senders", [])),
                "days": {day: {"questions": d["questions"], "distinct_senders": len(d["senders"])}
                         for day, d in sorted(days.items())},
                "intents": dict(intents.most_common()),
            }

    def report(self) -> str:
        s = self.summary()
        if not s["questions"]:
            return f"No questions recorded yet ({self.path})."
        lines = [f"Aid Atlas usage ({self.path})",
                 f"  questions answered: {s['questions']}",
                 f"  distinct senders:   {s['distinct_senders']}", "", "  by day (UTC):"]
        lines += [f"    {day}  {v['questions']:>5} questions  {v['distinct_senders']:>4} senders"
                  for day, v in s["days"].items()]
        lines += ["", "  by intent:"] + [f"    {k:<14}{v:>6}" for k, v in s["intents"].items()]
        lines += ["", "  (counts only: no message text, counties or sender addresses are stored)"]
        return "\n".join(lines)

    # -- storage ----------------------------------------------------------------------

    def _hash(self, sender: str) -> str:
        salt = self._data.get("salt")
        if not salt:
            salt = self._data["salt"] = secrets.token_hex(16)
        return hashlib.sha256(f"{salt}:{sender}".encode()).hexdigest()[:20]

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, sort_keys=True))
        tmp.replace(self.path)
