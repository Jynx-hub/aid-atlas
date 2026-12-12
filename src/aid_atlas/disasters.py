"""Named-disaster lookup: 'Winter Storm Uri' -> DR-4586-TX (+ EM-3554-TX).

FEMA declaration titles are generic ("SEVERE WINTER STORMS"), so popular names are
mapped explicitly, per state (Katrina is DR-1603 in Louisiana and EM-3216, the evacuation
emergency, in Texas). Anything not in the table falls back to DR/EM numbers or a title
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
    numbers_by_state: dict[str, tuple[int, ...]]  # state -> declaration numbers (DR first, then EM)
    aliases: tuple[str, ...]

    def numbers(self, state: str) -> tuple[int, ...]:
        return self.numbers_by_state.get(state.upper(), ())

    @property
    def states(self) -> list[str]:
        return list(self.numbers_by_state)


def _tx(*numbers: int) -> dict[str, tuple[int, ...]]:
    return {"TX": numbers}


# Every number below was checked against OpenFEMA FemaWebDisasterDeclarations v1 (disasterName,
# stateCode, declarationDate) on 2026-12-12. Do not add a number that hasn't been checked there.
_KATRINA_EVACUATION_EM = {
    "AR": 3215, "NC": 3222, "OK": 3219, "TN": 3217, "CO": 3224, "GA": 3218, "UT": 3223, "WV": 3221,
    "DC": 3226, "IL": 3230, "OR": 3228, "NM": 3229, "WA": 3227, "MI": 3225, "IA": 3239, "PA": 3235,
    "SD": 3234, "SC": 3233, "MO": 3232, "IN": 3238, "KS": 3236, "KY": 3231, "AZ": 3241, "VA": 3240,
    "WI": 3249, "CA": 3248, "ND": 3247, "CT": 3246, "NE": 3245, "ID": 3244, "NV": 3243, "MN": 3242,
    "MT": 3253, "MA": 3252, "MD": 3251, "OH": 3250, "NH": 3258, "NJ": 3257, "ME": 3256, "RI": 3255,
    "DE": 3263, "NY": 3262, "TX": 3216,
}

NAMED_DISASTERS: tuple[NamedDisaster, ...] = (
    NamedDisaster("Winter Storm Uri", _tx(4586, 3554),
                  ("winter storm uri", "uri", "2021 freeze", "february 2021 freeze", "texas freeze",
                   "2021 winter storm", "big freeze")),
    NamedDisaster("Hurricane Harvey", _tx(4332), ("hurricane harvey", "harvey")),
    NamedDisaster("Hurricane Ike", _tx(1791), ("hurricane ike", "ike")),
    NamedDisaster("Hurricane Rita", _tx(1606), ("hurricane rita", "rita")),
    NamedDisaster("Hurricane Beryl", _tx(4798), ("hurricane beryl", "beryl")),
    NamedDisaster("Tropical Storm Imelda", _tx(4466), ("tropical storm imelda", "imelda")),
    NamedDisaster("Tropical Storm Allison", _tx(1379), ("tropical storm allison", "allison")),
    NamedDisaster("COVID-19 pandemic", _tx(4485), ("covid-19", "covid", "pandemic", "coronavirus")),
    NamedDisaster("2015 Memorial Day floods", _tx(4223), ("memorial day floods", "memorial day flood")),
    NamedDisaster("2015 Halloween floods", _tx(4245), ("halloween floods", "halloween flood")),
    NamedDisaster("2016 Tax Day floods", _tx(4269), ("tax day floods", "tax day flood")),
    NamedDisaster("2011 Texas wildfires (Bastrop)", _tx(4029), ("bastrop fire", "bastrop wildfire", "2011 wildfires")),
    NamedDisaster("2023 winter storm (Mara)", _tx(4705), ("winter storm mara", "mara", "2023 winter storm")),
    NamedDisaster("2025 Hill Country floods", _tx(4879),
                  ("hill country floods", "hill country flood", "hill country flooding", "2025 hill country floods",
                   "july 2025 floods", "2025 texas floods", "kerr county floods", "guadalupe river flood",
                   "guadalupe river floods")),
    NamedDisaster("Hurricane Katrina",
                  {**{st: (n,) for st, n in _KATRINA_EVACUATION_EM.items()},
                   "LA": (1603, 3212), "MS": (1604, 3213), "AL": (1605, 3214, 3237), "FL": (1602, 3220)},
                  ("hurricane katrina", "katrina")),
    NamedDisaster("Hurricane Sandy",
                  {"NY": (4085, 3351), "NJ": (4086, 3354), "CT": (4087, 3353), "RI": (4089, 3355),
                   "DE": (4090, 3357), "MD": (4091, 3349), "VA": (4092, 3359), "WV": (4093, 3358),
                   "NH": (4095, 3360), "DC": (4096, 3352), "MA": (4097, 3350), "OH": (4098,),
                   "PA": (4099, 3356)},
                  ("hurricane sandy", "superstorm sandy", "sandy")),
    NamedDisaster("Hurricane Maria (2017)", {"PR": (4339, 3391), "VI": (4340, 3390)},
                  ("hurricane maria", "maria")),
    NamedDisaster("Hurricane Ian", {"FL": (4673, 4675, 3584), "SC": (4677, 3585), "NC": (3586,)},
                  ("hurricane ian", "ian")),
    NamedDisaster("Hurricane Helene",
                  {"FL": (4828, 3615), "NC": (4827, 3617), "SC": (4829, 3619), "GA": (4830, 3616),
                   "VA": (4831, 3621), "TN": (4832, 3620), "AL": (3618,), "KY": (4848,), "WV": (4851,)},
                  ("hurricane helene", "helene")),
    NamedDisaster("Hurricane Milton", {"FL": (4834, 4844, 3622, 3623)}, ("hurricane milton", "milton")),
)

_STOP = {"the", "a", "an", "just", "only", "storm", "disaster", "event", "of", "for", "in", "please"}


def find_named(text: str, state: str | None = None) -> NamedDisaster | None:
    """Longest alias found as a whole phrase in ``text`` (optionally only events declared in ``state``)."""
    low = f" {re.sub(r'[^a-z0-9-]+', ' ', text.lower())} "
    best: tuple[int, NamedDisaster] | None = None
    for nd in NAMED_DISASTERS:
        if state and not nd.numbers(state):
            continue
        for alias in nd.aliases:
            if f" {alias} " in low and (best is None or len(alias) > best[0]):
                best = (len(alias), nd)
    return best[1] if best else None


def name_for(number: int, state: str) -> str | None:
    """Popular name of a disaster number in a state ('Winter Storm Uri' for 4586 in TX)."""
    for nd in NAMED_DISASTERS:
        if number in nd.numbers(state):
            return nd.name
    return None


def canonical_number(number: int, state: str) -> int:
    """First declaration number of a named event (EM-3554 -> 4586 for Uri); others unchanged."""
    for nd in NAMED_DISASTERS:
        numbers = nd.numbers(state)
        if number in numbers:
            return numbers[0]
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
        numbers = named.numbers(state)
        return DisasterFilter(_label(named.name, numbers, decls, state), frozenset(numbers))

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


def declaration_prefix(number: int) -> str:
    """FEMA numbering: 1xxx/4xxx major disasters, 3xxx emergencies, 2xxx/5xxx fire management."""
    return {3: "EM", 2: "FM", 5: "FM"}.get(number // 1000, "DR")


def _label(name: str | None, numbers: tuple[int, ...], decls: list[Declaration], state: str) -> str:
    known = {d.disaster_number: d.fema_id for d in decls}
    ids = ", ".join(known.get(n, f"{declaration_prefix(n)}-{n}-{state.upper()}") for n in numbers)
    if name:
        return f"{name} ({ids})"
    titles = {d.disaster_number: d.title.title() for d in decls}
    first = titles.get(numbers[0])
    return f"{first} ({ids})" if first else ids
