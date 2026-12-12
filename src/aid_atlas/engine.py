"""Conversation engine: parse -> merge with per-sender memory -> analyze -> render.

Framework-free and synchronous, so the CLI, the tests and the uAgents wrapper all
drive the exact same code via ``AidAtlas.respond(sender, text)``.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date
from collections import OrderedDict
from dataclasses import dataclass, field, replace

from .analysis import by_disaster, by_year, find_county, rank_counties, summarize
from .config import DEFAULT_SINCE_YEAR, Settings
from .disasters import find_named, resolve_disaster
from .formatter import (
    METHODOLOGY,
    render_by_disaster,
    render_by_year,
    render_comparison,
    render_ranking,
    render_summary,
    sources_block,
)
from .geo import area_name, county_key, state_name
from .models import DisasterFilter, Filters, StateData
from .narration import Narrator
from .openfema import OpenFemaClient
from .parser import Intent, ParsedQuery, parse
from .population import BundledPopulation, CensusPopulation, PopulationAdapter
from .sources import AidRepository, load_sample

HELP_TEXT = """**Aid Atlas**: county-level FEMA aid analyst.

Ask things like:
- *How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?*
- *compare Harris* (side-by-side with the county you're on)
- *just Winter Storm Uri* (filter to one disaster; also Harvey, Ike, Beryl, COVID, or `DR-4586`)
- *by year*, *biggest disasters*, *only public assistance* (or individual assistance / hazard mitigation)
- *which Texas county got the most FEMA aid?*, *top 5 per person*
- *all disasters* / *all programs* (drop a filter), *since 2015*, *what about Galveston?*
- *sources* (how the numbers are computed), *reset* (forget this conversation)

I report Individual Assistance, Public Assistance and Hazard Mitigation dollars, the number of
declarations, rank among the state's counties, per-person vs the state, and the latest
declaration, with links to the OpenFEMA datasets. Every answer says which numbers are
live OpenFEMA and which come from the bundled sample."""


@dataclass
class ConversationContext:
    county: str | None = None
    state: str | None = None
    compare: list[str] = field(default_factory=list)
    since_year: int = DEFAULT_SINCE_YEAR
    disaster: DisasterFilter | None = None
    program: str | None = None
    updated_at: float = field(default_factory=time.time)


class ConversationMemory:
    """Per-sender context with a TTL and an LRU cap. Thread-safe."""

    def __init__(self, ttl_seconds: float = 3600, max_senders: int = 1000) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_senders = max_senders
        self._data: OrderedDict[str, ConversationContext] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sender: str) -> ConversationContext:
        with self._lock:
            ctx = self._data.get(sender)
            if ctx is None or time.time() - ctx.updated_at > self.ttl_seconds:
                return ConversationContext()
            self._data.move_to_end(sender)
            return replace(ctx, compare=list(ctx.compare))

    def put(self, sender: str, ctx: ConversationContext) -> None:
        with self._lock:
            ctx.updated_at = time.time()
            self._data[sender] = ctx
            self._data.move_to_end(sender)
            while len(self._data) > self.max_senders:
                self._data.popitem(last=False)

    def reset(self, sender: str) -> None:
        with self._lock:
            self._data.pop(sender, None)

    def __len__(self) -> int:
        return len(self._data)


class AidAtlas:
    def __init__(
        self,
        repository: AidRepository,
        population: PopulationAdapter | None = None,
        memory: ConversationMemory | None = None,
        narrator: Narrator | None = None,
    ) -> None:
        self.repo = repository
        self.population = population or BundledPopulation()
        self.memory = memory or ConversationMemory()
        self.narrator = narrator

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> AidAtlas:
        settings = settings or Settings.from_env()
        client = OpenFemaClient(settings.cache_dir, offline=settings.offline)
        population = CensusPopulation(settings.census_cache_dir, offline=settings.offline)
        return cls(AidRepository(client), population, narrator=Narrator(settings))

    # -- main entry ------------------------------------------------------------------

    def respond(self, sender: str, text: str) -> str:
        q = parse(text)
        if q.intent == Intent.HELP:
            return HELP_TEXT
        if q.intent == Intent.RESET:
            self.memory.reset(sender)
            return "Okay, I've cleared our conversation. Ask about any county, e.g. *Travis County TX since 2005*."
        if q.intent == Intent.SOURCES:
            ctx = self.memory.get(sender)
            provenance = self.repo.load_state(ctx.state).provenance if ctx.state else None
            return METHODOLOGY + "\n\n" + sources_block(provenance)
        if q.intent == Intent.RANKING:
            ctx = self.memory.get(sender)
            reply = self._ranking(ctx, q)
            if ctx.county is None and q.state and q.state != ctx.state:  # remember it for "top 5 per person"
                self.memory.put(sender, replace(ctx, state=q.state))
            return reply

        ctx = self.memory.get(sender)
        result = self._apply(q, ctx)
        if isinstance(result, str):  # clarification / error; context unchanged
            return result
        self.memory.put(sender, result)
        return self._answer(result, q.view)

    # -- context merging -----------------------------------------------------------------

    def _apply(self, q: ParsedQuery, ctx: ConversationContext) -> ConversationContext | str:
        new = replace(ctx, compare=list(ctx.compare))
        if q.since_year is not None and q.since_year > date.today().year:
            return f"{q.since_year} is in the future. Try a year like *since 2015*."
        if q.since_year is not None:
            new.since_year = q.since_year
            new.disaster = None
        if q.clear_program:
            new.program = None

        if q.intent == Intent.SUMMARY:
            if q.county:
                state = q.state or self._infer_state(q.county, ctx.state)
                if state is None:
                    return f"Which state is {q.county} County in? Try *{q.county} County, TX*."
                new.county, new.state, new.compare = q.county, state, []
                new.disaster, new.program = None, None
            elif not ctx.county:
                return self._need_county()
            if q.program:
                new.program = q.program
            if q.disaster_text:
                return self._with_disaster(new, q.disaster_text)
            return new

        if q.intent == Intent.COMPARE:
            if q.county:
                new.county = q.county
                new.state = q.state or self._infer_state(q.county, ctx.state)
            if not new.county or not new.state:
                return ("Compare with what? First ask about a county, e.g. *Travis County TX*, "
                        f"then say *compare {q.compare_county}*.")
            if q.compare_state and q.compare_state != new.state:
                return (f"I compare counties within one state for now ({state_name(new.state)}). "
                        f"Try a {state_name(new.state)} county, or ask about {area_name(q.compare_county, q.compare_state)} on its own.")
            if county_key(q.compare_county) == county_key(new.county):
                return f"That's the county we're already looking at ({new.county})."
            new.compare = [q.compare_county]
            new.program = q.program or new.program
            return new

        if q.intent == Intent.FILTER:
            if not ctx.county:
                return self._need_county()
            return self._with_disaster(new, q.disaster_text or "")

        if q.intent == Intent.CLEAR_FILTER:
            if not ctx.county:
                return self._need_county()
            new.disaster = None
            return new

        if ctx.county and q.state is None:
            return ("I didn't catch that. Try *compare Harris*, *just Winter Storm Uri*, *by year*, "
                    "*biggest disasters*, *only public assistance*, *since 2015*, or *help*.")
        return self._need_county()

    def _with_disaster(self, ctx: ConversationContext, text: str) -> ConversationContext | str:
        data = self.repo.load_state(ctx.state)
        resolved = resolve_disaster(text, ctx.state, data.declarations)
        if isinstance(resolved, DisasterFilter):
            ctx.disaster = resolved
            return ctx
        if isinstance(resolved, list):
            options = "\n".join(f"- `{d.fema_id}` {d.title.title()} ({d.declaration_date})" for d in resolved[:6])
            return f"Several {state_name(ctx.state)} disasters match *{_quote(text)}*. Which one?\n{options}"
        # "just Harris" or "for Galveston": a county, not a disaster
        found = find_county(data, text, self.population)
        if found:
            ctx.county, ctx.compare, ctx.disaster = found[1], [], None
            return ctx
        elsewhere = find_named(text)
        if elsewhere:  # a real named event, just not declared in this state
            states = ", ".join(elsewhere.states[:15]) + (" and others" if len(elsewhere.states) > 15 else "")
            return (f"{elsewhere.name} has no FEMA declaration in {state_name(ctx.state)} that I know of. "
                    f"It was declared in {states}. Ask about a county there, e.g. "
                    f"*{_example_county(elsewhere.states[0])} just {elsewhere.name}*.")
        return (f"I couldn't match *{_quote(text)}* to a {state_name(ctx.state)} disaster. Try a name like "
                "*Winter Storm Uri* or *Hurricane Harvey*, or a number like `DR-4586`.")

    def _infer_state(self, county: str, fallback: str | None) -> str | None:
        if fallback:
            return fallback
        states = self.population.states_for_county(county)
        if len(states) == 1:
            return states[0]
        covered = load_sample()["_meta"]["covered_counties"]
        return "TX" if county_key(county) in {county_key(c) for c in covered} else None

    @staticmethod
    def _need_county() -> str:
        return "Which county? For example: *How much FEMA aid has Travis County TX received since 2005?* (or *help*)"

    # -- answering ---------------------------------------------------------------------------

    def _ranking(self, ctx: ConversationContext, q: ParsedQuery) -> str:
        """Statewide ranking. Reuses the conversation's year/disaster/program filters for the same state."""
        state = q.state or ctx.state
        if state is None:
            return "Which state should I rank? Try *which Texas county got the most FEMA aid?*"
        if q.since_year is not None and q.since_year > date.today().year:
            return f"{q.since_year} is in the future. Try a year like *since 2015*."
        same = ctx.state == state
        since = q.since_year or (ctx.since_year if same else DEFAULT_SINCE_YEAR)
        disaster = ctx.disaster if same and q.since_year is None else None
        program = q.program or (None if q.clear_program or not same else ctx.program)
        data = self.repo.load_state(state)
        ranking = rank_counties(data, Filters(since, disaster, program), self.population,
                                metric=q.rank_metric, n=q.rank_n, order=q.rank_order)
        return render_ranking(ranking)

    def _answer(self, ctx: ConversationContext, view: str | None = None) -> str:
        data = self.repo.load_state(ctx.state)
        filters = Filters(ctx.since_year, ctx.disaster, ctx.program)
        main = summarize(data, ctx.county, filters, self.population)
        if ctx.compare:
            # A county unknown to the data is likely a typo: say so. A known county with nothing
            # under the current filter stays in the table as $0 next to the one that has data.
            unknown = [c for c in [ctx.county, *ctx.compare] if not find_county(data, c, self.population)]
            if unknown:
                return self._no_data(replace(ctx, county=unknown[0]), data)
            others = [summarize(data, c, filters, self.population) for c in ctx.compare]
            if not main.has_data and not any(o.has_data for o in others):
                return self._no_data(ctx, data)
            body = render_comparison([main, *others])
        elif not main.has_data:
            return self._no_data(ctx, data)
        elif view == "by_year":
            body = render_by_year(by_year(data, main, self.population))
        elif view == "disasters":
            body = render_by_disaster(by_disaster(data, main, self.population), data.declarations)
        else:
            body = render_summary(main)
        return self._narrate(body)

    def _narrate(self, body: str) -> str:
        if not self.narrator or not self.narrator.enabled:
            return body
        lead = self.narrator.narrate(body)
        if not lead:
            return body
        return f"_Summary (LLM-written from the figures below):_ {lead}\n\n{body}"

    def _no_data(self, ctx: ConversationContext, data: StateData) -> str:
        msg = (f"I found no FEMA aid records or declarations for **{area_name(ctx.county, ctx.state)}, {ctx.state}** "
               f"({Filters(ctx.since_year, ctx.disaster, ctx.program).describe()}).")
        if data.any_sample:
            covered = ", ".join(load_sample()["_meta"]["covered_counties"])
            msg += (f"\n\nI'm using the bundled SAMPLE for at least one dataset, and it only covers Texas: "
                    f"{covered}. Turn off offline mode (unset `AID_ATLAS_OFFLINE`) to query live OpenFEMA.")
        return msg


_EXAMPLE_COUNTIES = {"LA": "Orleans Parish, LA", "NY": "Richmond County, NY", "NJ": "Ocean County, NJ",
                     "PR": "San Juan Municipio, PR", "FL": "Lee County, FL", "NC": "Buncombe County, NC",
                     "MS": "Harrison County, MS", "TX": "Harris County, TX"}


def _example_county(state: str) -> str:
    return _EXAMPLE_COUNTIES.get(state, f"a county in {state}")


def _quote(text: str, limit: int = 60) -> str:
    """User text echoed inside markdown: no link/HTML/markup characters, bounded length."""
    clean = " ".join(re.sub(r"[\[\]()<>*_`|#!\\]", " ", text).split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"
