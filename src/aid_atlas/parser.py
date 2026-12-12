"""Deterministic rule-based parser for county FEMA-aid questions.

No LLM is involved: regexes plus small word lists. The parser only extracts what the
message says; merging with conversation memory happens in ``engine``.

Examples
  "How much FEMA aid has Travis County TX received since 2005 ...?"  -> SUMMARY Travis, TX, 2005
  "compare Harris"                                                    -> COMPARE Harris
  "just Winter Storm Uri"                                             -> FILTER "Winter Storm Uri"
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .disasters import find_named
from .geo import STATE_BY_NAME, STATES, clean_county


class Intent(str, Enum):
    GREETING = "greeting"
    THANKS = "thanks"
    LIMITS = "limits"
    HELP = "help"
    RESET = "reset"
    SOURCES = "sources"
    SUMMARY = "summary"
    COMPARE = "compare"
    FILTER = "filter"
    CLEAR_FILTER = "clear_filter"
    RANKING = "ranking"
    UNKNOWN = "unknown"


@dataclass
class ParsedQuery:
    intent: Intent
    county: str | None = None
    state: str | None = None
    compare_county: str | None = None
    compare_state: str | None = None
    since_year: int | None = None
    disaster_text: str | None = None
    program: str | None = None  # "IA" / "PA" / "HM": count only that program
    clear_program: bool = False  # "all programs"
    view: str | None = None  # "by_year" / "disasters" for one county; None = the normal summary
    rank_n: int = 5
    rank_metric: str = "total"  # or "per_person"
    rank_order: str = "most"  # or "least"


# Words that can never be part of a county name (used when scanning left from "County").
_STOPWORDS = {
    "how", "much", "many", "has", "have", "had", "did", "does", "do", "is", "was", "were", "are",
    "fema", "aid", "money", "funding", "dollars", "received", "receive", "get", "got", "gotten",
    "the", "for", "in", "of", "to", "with", "and", "vs", "versus", "against", "compare", "compared",
    "what", "about", "show", "me", "tell", "give", "since", "from", "on", "at", "by", "it", "that",
    "this", "county", "counties", "parish", "now", "also", "please", "same", "instead", "too",
    "per", "person", "capita", "resident", "total", "totals", "just", "only", "a", "an", "all",
    "disasters", "disaster", "how's", "whats", "what's", "hey", "hi", "hello", "so", "then",
    "which", "top", "most", "biggest", "largest", "highest", "every", "each",
    "year", "years", "yearly", "annual", "public", "individual", "assistance", "hazard", "mitigation",
    "costliest", "worst", "programs", "program",
}
_FILLER = _STOPWORDS | {"state", "average", "statewide", "overall", "rest", "whole"}

_COUNTY_WORD = r"(?:county|parish|borough)"
_GREETING_RE = re.compile(
    r"^\s*(?:(?:hi|hello|hey|hiya|howdy|yo|greetings|good (?:morning|afternoon|evening))(?:\s+there)?"
    r"|who are you|what are you|what is (?:this|aid atlas)|what's (?:this|aid atlas)|start)\s*[!.?,]*\s*$", re.I)
_THANKS_RE = re.compile(r"^\s*(?:thanks?(?: you)?|thx|ty|cheers|great|perfect|awesome|ok(?:ay)?|cool)"
                        r"(?:[\s,!.]+(?:so much|a lot|!+))*\s*[!.]*\s*$", re.I)
_LIMITS_RE = re.compile(
    r"\b(?:what (?:can't|can’t|cannot|can not) you do|limitations?|limits|caveats?|what (?:don't|don’t) you (?:know|cover|do)"
    r"|what (?:data )?(?:is|isn't|is not) (?:included|covered)|how accurate|can i trust|is this accurate)\b", re.I)
_HELP_RE = re.compile(r"^\s*(help|\?|commands|what can you do|how do i use)\b", re.I)
_RESET_RE = re.compile(r"^\s*(reset|start over|new (?:chat|conversation|question)|clear( context| memory)?)\s*[.!]?\s*$", re.I)
_SOURCES_RE = re.compile(r"\b(sources?|methodology|where does (?:the|this|your) data|how do you (?:calculate|compute))\b", re.I)
_CLEAR_FILTER_RE = re.compile(r"\b(all disasters|every disaster|remove (?:the )?filter|clear (?:the )?filter|no filter|drop (?:the )?filter)\b", re.I)
_SINCE_RE = re.compile(r"\b(?:since|from|after|starting(?: in)?|beginning(?: in)?)\s+((?:19|20)\d{2})\b", re.I)
_JUST_RE = re.compile(r"^\s*(?:(?:ok(?:ay)?|now|and|so)[,\s]+)?(?:just|only|filter (?:to|by)|limit (?:it )?to|for)\s+(?:the\s+)?(.+?)\s*[?.!]*\s*$", re.I)
_COMPARE_RE = re.compile(
    r"\b(?:compare(?:\s+(?:it|that|this|them))?(?:\s+(?:to|with|against))?|compared\s+(?:to|with)|vs\.?|versus|against)\s+(.+)$",
    re.I,
)
_SWITCH_RE = re.compile(r"^\s*(?:what|how)\s+about\s+(.+?)\s*[?.!]*\s*$", re.I)
_STATE_ABBR_RE = re.compile(r"(?<![A-Za-z-])([A-Z]{2})(?![A-Za-z-])")
_AMBIGUOUS_ABBR = {"IA", "PA", "OK", "IN", "ME", "OR", "HI", "DE", "MA", "AL", "CO", "ID", "MO", "OH", "VI"}
_LOWER_ABBR_RE = re.compile(
    rf"\b{_COUNTY_WORD}(,?)\s+([A-Za-z]{{2}})(?=\s*(?:[?.!,;]|$|\b(?:since|from|after|and|vs|versus)\b))",
    re.I,
)
# "which Texas county got the most", "top 5 counties", "top 5 per person": a statewide ranking
_RANKING_RE = re.compile(
    r"\b(?:(?:which|what)\b[^?]*\bcount(?:y|ies)\b[^?]*\b(?:most|least|highest|lowest|biggest|largest|top|fewest)\b"
    r"|(?:top|bottom)\s+(?:\d{1,2}\s+)?count(?:y|ies)\b|(?:top|bottom)\s+\d{1,2}\b"
    r"|rank(?:ing)?\s+(?:of\s+)?(?:all\s+)?(?:the\s+)?(?:\w+\s+)?count(?:y|ies)\b)",
    re.I,
)
_RANK_N_RE = re.compile(r"\b(?:top|bottom)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:\w+\s+)?count(?:y|ies)\b", re.I)
_PER_PERSON_RE = re.compile(r"\bper[- ](?:person|capita|resident|head)\b|\bper-?capita\b", re.I)
_LEAST_RE = re.compile(r"\b(?:least|lowest|fewest|smallest|bottom)\b", re.I)
MAX_RANK_N = 25

# Program filters: full names anywhere; IA / PA / HM only in "just PA" / "PA only" (PA is also Pennsylvania).
_PROGRAM_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("IA", re.compile(r"\b(?:individual assistance|individual aid|individuals and households|housing assistance|ihp)\b", re.I)),
    ("PA", re.compile(r"\bpublic assistance\b", re.I)),
    ("HM", re.compile(r"\b(?:hazard mitigation|mitigation|hmgp|hma)\b", re.I)),
)
_PROGRAM_ABBR_RE = re.compile(
    r"^\s*(?:(?:just|only)\s+(IA|PA|HM)(?:\s+only)?|(IA|PA|HM)\s+only)\s*[?.!]*\s*$", re.I)
_ALL_PROGRAMS_RE = re.compile(r"\b(?:all|every|any)\s+programs?\b|\ball\s+(?:types\s+of\s+)?aid\b", re.I)
_BY_YEAR_RE = re.compile(
    r"\b(?:by|per|each|every)\s+year\b|\byear[- ]by[- ]year\b|\byearly\b|\bannual(?:ly)?\b|\bover time\b"
    r"|\btrend\b", re.I)
_DISASTERS_RE = re.compile(
    r"\b(?:biggest|largest|top|costliest|most expensive|worst|main|major)\s+(?:\d{1,2}\s+)?"
    r"(?:disasters?|declarations?|events?|storms?)\b|\bwhich disasters\b|\bby disaster\b"
    r"|\bdisasters?\s+(?:ranked|by (?:cost|size|amount))\b", re.I)


def parse(text: str) -> ParsedQuery:
    msg = " ".join(text.strip().split())
    if not msg:
        return ParsedQuery(Intent.HELP)
    if _GREETING_RE.match(msg):
        return ParsedQuery(Intent.GREETING)
    if _THANKS_RE.match(msg):
        return ParsedQuery(Intent.THANKS)
    if _LIMITS_RE.search(msg):
        return ParsedQuery(Intent.LIMITS)
    if _HELP_RE.search(msg):
        return ParsedQuery(Intent.HELP)
    if _RESET_RE.search(msg):
        return ParsedQuery(Intent.RESET)

    since = _since(msg)
    counties = _counties_with_keyword(msg)
    state = _find_state(msg)
    mods = _modifiers(msg)

    if mods["view"] is None and _RANKING_RE.search(msg) and len(counties) < 2:
        m = _RANK_N_RE.search(msg)
        n = int(m.group(1) or m.group(2)) if m else 5
        return ParsedQuery(Intent.RANKING, state=state or _state_before_county_word(msg), since_year=since,
                           program=mods["program"],
                           clear_program=mods["clear_program"], rank_n=max(1, min(n, MAX_RANK_N)),
                           rank_metric="per_person" if _PER_PERSON_RE.search(msg) else "total",
                           rank_order="least" if _LEAST_RE.search(msg) else "most")
    q = _parse_rest(msg, since, counties, state,
                    modifier_only=bool(mods["program"] or mods["clear_program"] or mods["view"]))
    for key, value in mods.items():
        setattr(q, key, value)
    return q


def _modifiers(msg: str) -> dict:
    """Program filter and answer view: they ride along with any county or follow-up message."""
    program = None
    m = _PROGRAM_ABBR_RE.match(msg)
    if m:
        program = (m.group(1) or m.group(2)).upper()
    else:
        for code, rx in _PROGRAM_RES:
            if rx.search(msg):
                program = code
                break
    view = "by_year" if _BY_YEAR_RE.search(msg) else "disasters" if _DISASTERS_RE.search(msg) else None
    return {"program": program, "clear_program": bool(_ALL_PROGRAMS_RE.search(msg)), "view": view}


def _parse_rest(msg: str, since: int | None, counties: list[str], state: str | None, *,
                modifier_only: bool) -> ParsedQuery:

    # "compare Harris" / "vs Harris County" / "compare per person vs Texas" (state-only -> not a compare)
    cm = _COMPARE_RE.search(msg)
    if cm:
        if len(counties) >= 2:
            return ParsedQuery(Intent.COMPARE, county=counties[0], state=state,
                               compare_county=counties[1], compare_state=state, since_year=since)
        pair = _pair(cm.group(1))
        if pair:
            (a, a_state), (b, b_state) = pair
            st = a_state or b_state or state
            return ParsedQuery(Intent.COMPARE, county=a, state=st, compare_county=b,
                               compare_state=b_state or st, since_year=since)
        target_county, target_state = _target(cm.group(1))
        if target_county:
            others = [c for c in counties if not _same(c, target_county)]
            primary = others[0] if others else None
            return ParsedQuery(Intent.COMPARE, county=primary, state=state if primary else None,
                               compare_county=target_county, compare_state=target_state, since_year=since)

    if _CLEAR_FILTER_RE.search(msg):
        return ParsedQuery(Intent.CLEAR_FILTER, since_year=since)

    jm = _JUST_RE.match(msg)
    if jm and not counties and not modifier_only:
        return ParsedQuery(Intent.FILTER, disaster_text=jm.group(1), since_year=since)

    disaster_text = None
    named = find_named(msg)
    if named:
        disaster_text = named.name

    sm = _SWITCH_RE.match(msg)
    if sm and not counties and not (named and find_named(sm.group(1))):  # "what about the 2021 freeze?"
        target_county, target_state = _target(sm.group(1))
        if target_county:
            return ParsedQuery(Intent.SUMMARY, county=target_county, state=target_state,
                               since_year=since, disaster_text=disaster_text)

    if counties:
        return ParsedQuery(Intent.SUMMARY, county=counties[0], state=state, since_year=since,
                           disaster_text=disaster_text)
    if disaster_text:
        return ParsedQuery(Intent.FILTER, disaster_text=disaster_text, since_year=since)
    if _SOURCES_RE.search(msg):
        return ParsedQuery(Intent.SOURCES)
    if since is not None or modifier_only:
        return ParsedQuery(Intent.SUMMARY, since_year=since)
    return ParsedQuery(Intent.UNKNOWN, state=state)


# -- helpers ----------------------------------------------------------------------


def _since(msg: str) -> int | None:
    m = _SINCE_RE.search(msg)
    return int(m.group(1)) if m else None


def _same(a: str, b: str) -> bool:
    return clean_county(a).lower() == clean_county(b).lower()


def _words(s: str) -> list[str]:
    # Unicode letters, so "Doña Ana" / "Trávis" stay whole words (accents fold in county_key)
    return re.findall(r"[^\W\d_](?:[^\W\d_]|[.'\-])*", s)


def _counties_with_keyword(msg: str) -> list[str]:
    """Every 'X County' / 'X Parish' mention, scanning up to 3 words left of the keyword."""
    found: list[str] = []
    for m in re.finditer(rf"\b{_COUNTY_WORD}\b", msg, re.I):
        left = _words(msg[: m.start()])
        name: list[str] = []
        for w in reversed(left[-3:]):
            if w.lower().strip(".'") in _STOPWORDS or (w.isupper() and len(w) == 2 and w in STATES):
                break
            name.insert(0, w)
        if name:
            county = clean_county(" ".join(name))
            if county and county not in found:
                found.append(county)
    return found


def _find_state(msg: str) -> str | None:
    """Uppercase abbreviations ('TX') win; full names count unless they name a county
    ('Washington County' is not the state of Washington)."""
    for m in _STATE_ABBR_RE.finditer(msg):
        abbr = m.group(1)
        if abbr not in STATES:
            continue
        # "IA"/"PA" are also program names, "OK"/"IN"/"ME" ordinary words: require "County, PA" / ", PA".
        if abbr in _AMBIGUOUS_ABBR and not re.search(rf"(?:{_COUNTY_WORD},?|,)\s*$", msg[: m.start()], re.I):
            continue
        return abbr
    # Lowercase right after the county word: "jefferson county, al", "harris county ga".
    # Ambiguous words ("in", "or", "ok") count only with a comma: "travis county, ok".
    for m in _LOWER_ABBR_RE.finditer(msg):
        abbr = m.group(2).upper()
        if abbr in STATES and (m.group(1) or abbr not in _AMBIGUOUS_ABBR - {"AL"}):
            return abbr
    low = msg.lower()
    for name in sorted(STATE_BY_NAME, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b(?!\s+{_COUNTY_WORD}\b)", low):
            return STATE_BY_NAME[name]
    return None


def _state_before_county_word(msg: str) -> str | None:
    """'which Texas county ...' names the state for a ranking (elsewhere 'Texas County' is a county)."""
    low = msg.lower()
    for name in sorted(STATE_BY_NAME, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\s+count(?:y|ies)\b", low):
            return STATE_BY_NAME[name]
    return None


def _pair(fragment: str) -> tuple[tuple[str, str | None], tuple[str, str | None]] | None:
    """'Travis and Harris' / 'Bexar & Dallas TX' -> two targets, else None."""
    parts = re.split(r"\s+(?:and|&)\s+", fragment, maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return None
    a, b = _target(parts[0]), _target(parts[1])
    if not a[0] or not b[0]:
        return None
    return (a[0], a[1]), (b[0], b[1])


def _target(fragment: str) -> tuple[str | None, str | None]:
    """Parse the thing after 'compare'/'what about': ('Harris', 'TX'), (None, 'TX') for a state."""
    frag = re.split(r"[?!;]|\b(?:since|from|after|for|during|in terms of)\b", fragment, maxsplit=1, flags=re.I)[0]
    state = _find_state(frag)
    with_kw = _counties_with_keyword(frag)
    if with_kw:
        return with_kw[0], state
    # strip state names / abbreviations, then filler words
    cleaned = frag
    for name in STATE_BY_NAME:
        cleaned = re.sub(rf"\b{re.escape(name)}\b", " ", cleaned, flags=re.I)
    cleaned = _STATE_ABBR_RE.sub(lambda m: " " if m.group(1) in STATES else m.group(1), cleaned)
    words = [w for w in _words(cleaned) if w.lower().strip(".'") not in _FILLER]
    if not words or len(words) > 3:
        return None, state
    return clean_county(" ".join(words)), state
