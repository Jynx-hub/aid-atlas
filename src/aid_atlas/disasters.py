"""Named-disaster lookup: 'Winter Storm Uri' -> DR-4586-TX (+ EM-3554-TX).

FEMA declaration titles are generic ("SEVERE WINTER STORMS"), so popular names are
mapped explicitly. Anything not in the table falls back to DR/EM numbers or a title
keyword search over the state's declarations.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .models import Declaration, DisasterFilter


@dataclass(frozen=True)
class NamedDisaster:
    name: str
    state: str
    numbers: tuple[int, ...]
    aliases: tuple[str, ...]


NAMED_DISASTERS: tuple[NamedDisaster, ...] = (
    NamedDisaster("Winter Storm Uri", "TX", (4586, 3554),
                  ("winter storm uri", "uri", "2021 freeze", "february 2021 freeze", "texas freeze",
                   "2021 winter storm", "big freeze")),
    NamedDisaster("Hurricane Harvey", "TX", (4332,), ("hurricane harvey", "harvey")),
    NamedDisaster("Hurricane Ike", "TX", (1791,), ("hurricane ike", "ike")),
    NamedDisaster("Hurricane Rita", "TX", (1606,), ("hurricane rita", "rita")),
    NamedDisaster("Hurricane Beryl", "TX", (4798,), ("hurricane beryl", "beryl")),
    NamedDisaster("Tropical Storm Imelda", "TX", (4466,), ("tropical storm imelda", "imelda")),
    NamedDisaster("Tropical Storm Allison", "TX", (1379,), ("tropical storm allison", "allison")),
    NamedDisaster("COVID-19 pandemic", "TX", (4485,), ("covid-19", "covid", "pandemic", "coronavirus")),
    NamedDisaster("2015 Memorial Day floods", "TX", (4223,), ("memorial day floods", "memorial day flood")),
    NamedDisaster("2015 Halloween floods", "TX", (4245,), ("halloween floods", "halloween flood")),
    NamedDisaster("2016 Tax Day floods", "TX", (4269,), ("tax day floods", "tax day flood")),
    NamedDisaster("2011 Texas wildfires (Bastrop)", "TX", (4029,), ("bastrop fire", "bastrop wildfire", "2011 wildfires")),
    NamedDisaster("2023 winter storm (Mara)", "TX", (4705,), ("winter storm mara", "mara", "2023 winter storm")),
)

_STOP = {"the", "a", "an", "just", "only", "storm", "disaster", "event", "of", "for", "in", "please"}


def find_named(text: str, state: str | None = None) -> NamedDisaster | None:
    """Longest alias found as a whole phrase in ``text`` (optionally state-restricted)."""
    low = f" {re.sub(r'[^a-z0-9-]+', ' ', text.lower())} "
    best: tuple[int, NamedDisaster] | None = None
    for nd in NAMED_DISASTERS:
        if state and nd.state != state.upper():
            continue
        for alias in nd.aliases:
            if f" {alias} " in low and (best is None or len(alias) > best[0]):
                best = (len(alias), nd)
    return best[1] if best else None


def name_for(number: int, state: str) -> str | None:
    """Popular name of a disaster number in a state ('Winter Storm Uri' for 4586 in TX)."""
    for nd in NAMED_DISASTERS:
        if nd.state == state.upper() and number in nd.numbers:
            return nd.name
    return None


def canonical_number(number: int, state: str) -> int:
    """First declaration number of a named event (EM-3554 -> 4586 for Uri); others unchanged."""
    for nd in NAMED_DISASTERS:
        if nd.state == state.upper() and number in nd.numbers:
            return nd.numbers[0]
    return number


def resolve_disaster(
    text: str, state: str, declarations: Iterable[Declaration]
) -> DisasterFilter | list[Declaration] | None:
    """Resolve free text to a DisasterFilter.

    Returns a DisasterFilter on success, a list of candidate declarations when the
    text is ambiguous, or None when nothing matches.
    """
    decls = [d for d in declarations if d.state == state.upper()]

    named = find_named(text, state)
    if named:
        return DisasterFilter(_label(named.name, named.numbers, decls, state), frozenset(named.numbers))

    ids = [int(n) for n in re.findall(r"\b(?:dr|em|fm)[- ]?(\d{3,4})\b", text, re.IGNORECASE)]
    if ids:
        return DisasterFilter(_label(None, tuple(ids), decls, state), frozenset(ids))

    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2]
    if not words:
        return None
    by_number: dict[int, Declaration] = {}
    for d in decls:
        hay = f"{d.title} {d.incident_type} {d.declaration_date.year}".lower()
        if all(w in hay for w in words):
            by_number.setdefault(d.disaster_number, d)
    if len(by_number) == 1:
        number, d = next(iter(by_number.items()))
        return DisasterFilter(_label(None, (number,), decls, state), frozenset({number}))
    if by_number:
        return sorted(by_number.values(), key=lambda d: d.declaration_date, reverse=True)
    return None


def _label(name: str | None, numbers: tuple[int, ...], decls: list[Declaration], state: str) -> str:
    known = {d.disaster_number: d.fema_id for d in decls}
    ids = ", ".join(known.get(n, f"#{n}-{state.upper()}") for n in numbers)
    if name:
        return f"{name} ({ids})"
    titles = {d.disaster_number: d.title.title() for d in decls}
    first = titles.get(numbers[0])
    return f"{first} ({ids})" if first else ids
