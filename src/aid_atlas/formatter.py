"""Markdown rendering for chat replies (ASI:One renders markdown).

Reply shape: a bold one-sentence headline, a small table, one or two compact facts lines,
then a single *Data* line (provenance) and a single *Cite* line (dataset names linked to
their OpenFEMA pages, plus the retrieval date). The long source list and the API query
links live in the ``sources`` reply.
"""

from __future__ import annotations

from collections.abc import Mapping

from .analysis import MIN_POPULATION_PER_PERSON, Breakdown, CountySummary, Ranking
from .disasters import name_for
from .geo import area_name, state_name
from .models import WARMING_NOTE, PROGRAM_LABELS, PROGRAM_NAMES, PROGRAMS, DatasetProvenance, Declaration, Filters
from .openfema import DATASETS, DISASTER_PAGE_URL

# Honest but small: one italic line under the headline, plus "(sample)" in the table header.
SAMPLE_NOTE = ("_SAMPLE DATA: illustrative amounts from the bundled sample, not real FEMA totals. "
               "Online mode fetches live OpenFEMA numbers._")
PARTLY_SAMPLE_NOTE = ("_SAMPLE DATA in rows tagged (sample): those amounts are illustrative, not real FEMA "
                      "totals. The rest is live OpenFEMA._")

# Dataset groups for the cite line (housing owners + renters read as one source).
_CITE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Disaster Declarations Summaries v2", ("declarations",)),
    ("Housing Assistance Owners & Renters v2", ("housing_owners", "housing_renters")),
    ("Public Assistance Funded Projects Details v2", ("pa_projects",)),
    ("HMA Subapplications v2", ("hma_subapplications",)),
)


def money(x: float) -> str:
    sign = "-" if x < 0 else ""
    x = abs(x)
    if x >= 1e9:
        return f"{sign}${x / 1e9:,.2f}B"
    if x >= 1e6:
        return f"{sign}${x / 1e6:,.1f}M"
    if x >= 1e3:
        return f"{sign}${x / 1e3:,.0f}K"
    return f"{sign}${x:,.0f}"


def per_person(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.0f}"


def ratio(x: float | None) -> str:
    if x is None:
        return "n/a"
    return f"{x:.2f}x" if x < 1 else f"{x:.1f}x"


def times(x: float) -> str:
    """Multiplier for running text; huge ratios read as 'over 100x' rather than '1227.7x'."""
    return "over 100x" if x >= 100 else f"{x:.1f}x"


def _n(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def all_sample(provenance: Mapping[str, DatasetProvenance]) -> bool:
    return bool(provenance) and all(p.is_sample for p in provenance.values())


def any_sample(provenance: Mapping[str, DatasetProvenance]) -> bool:
    return any(p.is_sample for p in provenance.values())


WARMING_TEXT = ("_Fetching live OpenFEMA data for this state in the background, so these are SAMPLE figures "
                "for now (illustrative, not real FEMA totals). Ask again in a minute for live numbers._")


def is_warming(provenance: Mapping[str, DatasetProvenance]) -> bool:
    return any(p.note == WARMING_NOTE for p in provenance.values())


def sample_note(provenance: Mapping[str, DatasetProvenance]) -> list[str]:
    if is_warming(provenance):
        return [WARMING_TEXT, ""]
    if all_sample(provenance):
        return [SAMPLE_NOTE, ""]
    if any_sample(provenance):
        return [PARTLY_SAMPLE_NOTE, ""]
    return []


def amount_header(provenance: Mapping[str, DatasetProvenance]) -> str:
    return "Amount (sample)" if all_sample(provenance) else "Amount"


def _row_tag(provs: list[DatasetProvenance], provenance: Mapping[str, DatasetProvenance]) -> str:
    """Per-row tags only when an answer mixes live and sample datasets."""
    if not any_sample(provenance) or all_sample(provenance) or not provs:
        return ""
    if all(p.is_sample for p in provs):
        return " _(sample)_"
    if any(p.is_sample for p in provs):
        return " _(partly sample)_"
    return ""


def _programs(f: Filters) -> tuple[str, ...]:
    return (f.program,) if f.program else PROGRAMS


def decl_link(d: Declaration) -> str:
    return f"[{d.fema_id}]({DISASTER_PAGE_URL.format(number=d.disaster_number)})"


def _decl_line(d: Declaration) -> str:
    return f"{decl_link(d)} {d.title.title()} ({d.declaration_date.isoformat()})"


def _rank_scope(s: CountySummary) -> str:
    if all_sample(s.provenance):
        return f"{s.rank_of} counties in the sample"
    return f"{s.rank_of} {state_name(s.state)} counties with aid"


def headline(s: CountySummary) -> str:
    st = state_name(s.state)
    if s.total <= 0:
        return (f"**{s.area} had {_n(len(s.declarations), 'FEMA declaration')} {s.filters.phrase()}, "
                f"but no matching {s.filters.what()} dollars in these datasets.**")
    parts = [f"**{s.area} received {money(s.total)} in {s.filters.what()} {s.filters.phrase()}"]
    tail = []
    if s.per_capita is not None:
        pp = f"{per_person(s.per_capita)} per person"
        if s.per_capita_ratio is not None:
            pp += f" vs {per_person(s.state_per_capita)} for {st} ({ratio(s.per_capita_ratio)})"
        tail.append(pp)
    if s.rank is not None:
        tail.append(f"#{s.rank} of {_rank_scope(s)}")
    if tail:
        parts.append(": " + ", ".join(tail))
    return "".join(parts) + ".**"


def _declarations_fact(s: CountySummary) -> str:
    noun = "disaster" if s.filters.disaster else "declaration"
    kinds = [_n(s.n_major, "major disaster"), _n(s.n_emergency, "emergency", "emergencies")]
    if s.n_fire:
        kinds.append(_n(s.n_fire, "fire declaration"))
    text = f"**Declarations:** {_n(len(s.declarations), noun)} ({', '.join(kinds)})"
    if s.latest:
        text += f" · **latest** {_decl_line(s.latest)}"
    return text


def render_summary(s: CountySummary) -> str:
    lines = [f"### {s.area}, {s.state}: FEMA aid {s.filters.describe()}", "", headline(s), ""]
    lines += sample_note(s.provenance)
    lines += [f"| Program | {amount_header(s.provenance)} |", "|---|---:|"]
    for p in _programs(s.filters):
        lines.append(f"| {PROGRAM_LABELS[p]}{_row_tag(s.program_provenance(p), s.provenance)} "
                     f"| {money(s.by_program[p])} |")
    lines += [f"| **Total** | **{money(s.total)}** |", ""]

    lines.append(f"- {_declarations_fact(s)}")
    if s.per_capita is None:  # otherwise per person and rank are in the headline
        lines.append(f"- **Per person:** n/a (no population figure for {s.area})")
    if s.undated_excluded > 0:
        lines.append(f"- _{money(s.undated_excluded)} in records with no date is left out._")
    lines += ["", footer(s.provenance, s.population_source)]
    return "\n".join(lines)


def render_comparison(summaries: list[CountySummary]) -> str:
    first = summaries[0]
    st = state_name(first.state)
    names = " vs ".join(s.area for s in summaries)
    lines = [f"### {names}, {first.state}: FEMA aid {first.filters.describe()}", "",
             comparison_headline(summaries[0], summaries[1]), ""]
    lines += sample_note(first.provenance)
    unit = " (sample)" if all_sample(first.provenance) else ""
    lines.append(f"| {unit.strip()} | " + " | ".join(s.county for s in summaries) + " |")
    lines.append("|---|" + "---:|" * len(summaries))
    for p in _programs(first.filters):
        lines.append(f"| {PROGRAM_LABELS[p]}{_row_tag(first.program_provenance(p), first.provenance)} | "
                     + " | ".join(money(s.by_program[p]) for s in summaries) + " |")
    lines.append("| **Total** | " + " | ".join(f"**{money(s.total)}**" for s in summaries) + " |")
    lines.append("| Per person | " + " | ".join(per_person(s.per_capita) for s in summaries) + " |")
    lines.append(f"| x {st} per-person rate | " + " | ".join(ratio(s.per_capita_ratio) for s in summaries) + " |")
    lines.append("| Declarations (DR/EM) | "
                 + " | ".join(f"{len(s.declarations)} ({s.n_major}/{s.n_emergency})" for s in summaries) + " |")
    lines.append("| Rank | " + " | ".join(f"#{s.rank} of {s.rank_of}" if s.rank else "n/a" for s in summaries) + " |")
    lines.append("")
    lines.append(f"- **{st} per person:** {per_person(first.state_per_capita)} "
                 f"({money(first.state_total)} statewide)")
    for s in summaries:
        if s.latest:
            lines.append(f"- **Latest for {s.county}:** {_decl_line(s.latest)}")
    lines += ["", footer(first.provenance, first.population_source)]
    return "\n".join(lines)


def comparison_headline(a: CountySummary, b: CountySummary) -> str:
    if a.per_capita and b.per_capita:
        hi, lo = (a, b) if a.per_capita >= b.per_capita else (b, a)
        return (f"**{hi.county} received {times(hi.per_capita / lo.per_capita)} as much per person as "
                f"{lo.county} ({per_person(hi.per_capita)} vs {per_person(lo.per_capita)}); "
                f"in total dollars {_bigger(a, b)}.**")
    return f"**In total dollars {a.filters.phrase()}, {_bigger(a, b)}.**"


def _bigger(a: CountySummary, b: CountySummary) -> str:
    if a.total == b.total:
        return f"they are equal ({money(a.total)})"
    hi, lo = (a, b) if a.total > b.total else (b, a)
    if lo.total == 0:
        return f"{hi.county} got {money(hi.total)} and {lo.county} none"
    return f"{hi.county} got {times(hi.total / lo.total)} as much ({money(hi.total)} vs {money(lo.total)})"


# -- ranking / by year / by disaster ------------------------------------------------------


def render_ranking(r: Ranking) -> str:
    st = state_name(r.state)
    per = r.metric == "per_person"
    which = "Bottom" if r.order == "least" else "Top"
    by = f"{r.filters.what()} per person" if per else r.filters.what()
    lines = [f"### {which} {len(r.rows)} {st} counties by {by}, {r.filters.describe()}", ""]
    if not r.rows:
        lines.append(f"No {st} county has matching {r.filters.what()} records {r.filters.phrase()}.")
        if per and r.no_population:
            lines.append(f"({r.no_population} counties with aid have no population figure in the table I have.)")
        lines += ["", footer(r.provenance, r.population_source)]
        return "\n".join(lines)

    top = r.rows[0]
    word = "least" if r.order == "least" else "most"
    if per:
        head = (f"**{area_name(top.county, r.state)} received the {word} {r.filters.what()} per person "
                f"{r.filters.phrase()}: {per_person(top.per_capita)} per resident ({money(top.total)} total).**")
    else:
        share = f", {top.total / r.state_total:.0%} of the {st} total" if r.state_total > 0 else ""
        head = (f"**{area_name(top.county, r.state)} received the {word} {r.filters.what()} {r.filters.phrase()}: "
                f"{money(top.total)}{share}.**")
    lines += [head, ""]
    lines += sample_note(r.provenance)
    unit = " (sample)" if all_sample(r.provenance) else ""
    lines += [f"| # | County | Total{unit} | Per person |", "|---:|---|---:|---:|"]
    start = 1 if r.order == "most" else r.counties_ranked
    for i, row in enumerate(r.rows):
        pos = start + i if r.order == "most" else start - i
        lines.append(f"| {pos} | {row.county} | {money(row.total)} | {per_person(row.per_capita)} |")
    lines.append("")
    scope = (f"the {r.counties_ranked} counties in the bundled sample (real {st} has many more)"
             if all_sample(r.provenance) else f"{r.counties_ranked} {st} counties with matching aid")
    note = f"- Ranked among {scope}. Tribal areas are not counties and are not ranked."
    if per:
        left = []
        if r.small_excluded:
            left.append(f"{r.small_excluded} with under {MIN_POPULATION_PER_PERSON:,} residents")
        if r.no_population:
            left.append(f"{r.no_population} with no population figure")
        if left:
            note += " Per person leaves out " + " and ".join(left) + "."
    lines.append(note)
    if r.state_population and r.state_total:
        lines.append(f"- **{st}:** {money(r.state_total)} statewide, {per_person(r.state_total / r.state_population)} "
                     "per person.")
    other = "total dollars" if per else "per person"
    lines.append(f"- Next: *{top.county} County {r.state}* for its breakdown, or *top 5 {other}*.")
    lines += ["", footer(r.provenance, r.population_source)]
    return "\n".join(lines)


def render_by_year(b: Breakdown) -> str:
    s = b.summary
    progs = _programs(s.filters)
    lines = [f"### {s.area}, {s.state}: {s.filters.what()} by year, {s.filters.describe()}", ""]
    if s.total > 0:
        best_year, best = max(((y, v) for y, v in b.rows if y is not None), key=lambda kv: Breakdown.total(kv[1]))
        lines.append(f"**{s.area}'s biggest year was {best_year}: {money(Breakdown.total(best))}, "
                     f"{Breakdown.total(best) / s.total:.0%} of its {money(s.total)} {s.filters.phrase()}.**")
    else:
        lines.append(headline(s))
    lines.append("")
    lines += sample_note(s.provenance)
    unit = " (sample)" if all_sample(s.provenance) else ""
    head = " | ".join(PROGRAM_NAMES[p] for p in progs) if len(progs) > 1 else ""
    lines.append("| Year | " + (head + " | " if head else "") + f"Total{unit} | Declarations |")
    lines.append("|---|" + "---:|" * (len(progs) + 2 if head else 2))
    for year, v in b.rows:
        cells = " | ".join(money(v[p]) for p in progs) + " | " if head else ""
        lines.append(f"| {year} | {cells}{money(Breakdown.total(v))} | {b.declarations_by_year.get(year, 0)} |")
    lines += ["", "- _Years: declaration year (PA, housing) or fiscal year (Hazard Mitigation)._", "",
              footer(s.provenance, s.population_source)]
    return "\n".join(lines)


def render_by_disaster(b: Breakdown, declarations: list[Declaration], n: int = 5) -> str:
    s = b.summary
    first = {}
    for d in sorted(declarations, key=lambda d: d.declaration_date):
        first.setdefault(d.disaster_number, d)

    def label(number: int | None) -> str:
        if number is None:
            return "Mitigation grants not tied to a disaster (BRIC/FMA/PDM)"
        d = first.get(number)
        name = name_for(number, s.state) or (d.title.title() if d else f"Disaster #{number}")
        return f"{name} ({decl_link(d)}, {d.declaration_date.year})" if d else name

    lines = [f"### {s.area}, {s.state}: biggest disasters by {s.filters.what()}, {s.filters.describe()}", ""]
    if not b.rows:
        lines += [headline(s), "", footer(s.provenance, s.population_source)]
        return "\n".join(lines)
    top_number, top = b.rows[0]
    lines += [f"**{s.area}'s costliest {'item' if top_number is None else 'disaster'} {s.filters.phrase()} was "
              f"{label(top_number)}: {money(Breakdown.total(top))}, {Breakdown.total(top) / s.total:.0%} of its total.**",
              ""]
    lines += sample_note(s.provenance)
    unit = " (sample)" if all_sample(s.provenance) else ""
    progs = _programs(s.filters)
    head = " | ".join(p for p in progs) if len(progs) > 1 else ""
    lines.append("| # | Disaster | " + (head + " | " if head else "") + f"Total{unit} |")
    lines.append("|---:|---|" + "---:|" * (len(progs) + 1 if head else 1))
    for i, (number, v) in enumerate(b.rows[:n], 1):
        cells = " | ".join(money(v[p]) for p in progs) + " | " if head else ""
        lines.append(f"| {i} | {label(number)} | {cells}{money(Breakdown.total(v))} |")
    more = len(b.rows) - n
    lines.append("")
    if more > 0:
        lines.append(f"- {more} more disasters with smaller amounts. Filter to one with *just <name>*.")
    if head:
        lines.append("- _IA = Individual Assistance, PA = Public Assistance, HM = Hazard Mitigation._")
    lines += ["", footer(s.provenance, s.population_source)]
    return "\n".join(lines)


# -- provenance + citation ------------------------------------------------------------


def data_line(provenance: Mapping[str, DatasetProvenance], population_source: str | None) -> str:
    labels = {p.label() for p in provenance.values()}
    if all_sample(provenance):
        data = "bundled SAMPLE"
    elif len(labels) == 1:
        data = labels.pop()
    else:
        live = [k for k, p in provenance.items() if not p.is_sample]
        sample = [k for k, p in provenance.items() if p.is_sample]
        data = (f"live OpenFEMA for {len(live)} datasets; cached SAMPLE for "
                + ", ".join(DATASETS[k].title for k in sample))
    pop = f" · population: {population_source}" if population_source else ""
    return f"_Data: {data}{pop} · say **sources** for the method and API queries._"


def retrieved_on(provenance: Mapping[str, DatasetProvenance]) -> str | None:
    dates = sorted(p.fetched_at[:10] for p in provenance.values() if p.fetched_at and not p.is_sample)
    return dates[0] if dates else None


def cite_line(provenance: Mapping[str, DatasetProvenance]) -> str:
    if all_sample(provenance):
        return "_Cite: not citable. These are sample figures; ask again in online mode for live OpenFEMA data._"
    names = "; ".join(f"[{title}]({DATASETS[keys[0]].docs_url})" for title, keys in _CITE_GROUPS)
    when = retrieved_on(provenance)
    caveat = " (some figures are sample; do not cite those)" if any_sample(provenance) else ""
    return (f"_How to cite: FEMA, OpenFEMA {names}" + (f", retrieved {when}" if when else "")
            + f"; analysis by Aid Atlas{caveat}._")


def footer(provenance: Mapping[str, DatasetProvenance], population_source: str | None) -> str:
    return data_line(provenance, population_source) + "\n" + cite_line(provenance)


def sources_block(provenance: Mapping[str, DatasetProvenance] | None = None) -> str:
    lines = ["**Sources**"]
    for key, ep in DATASETS.items():
        extra = ""
        p = (provenance or {}).get(key)
        if p is not None:
            extra = f": {p.label()}"
            if p.query_url:
                extra += f" ([API query used]({p.query_url}))"
        lines.append(f"- [{ep.title}]({ep.docs_url}){extra}")
    return "\n".join(lines)


METHODOLOGY = """**How Aid Atlas counts dollars**
- **Individual Assistance** = `totalApprovedIhpAmount` from Housing Assistance Owners v2 + Renters v2 (IHP only; SBA loans and other IA are not included).
- **Public Assistance** = `federalShareObligated` from Public Assistance Funded Projects Details v2. Projects tagged "Statewide" count toward the state total but no county.
- **Hazard Mitigation** = `totalObligatedAmount` (else `federalShareAmount`) from HMA Subapplications v2. Pending, withdrawn, denied or not-selected subapplications are left out; multi-county subapplications are split evenly.
- **Years** come from the declaration date (PA), fiscal year (HMA) or the disaster's declaration date (housing).
- **Per person** = dollars / the Census Bureau's April 1, 2020 population base (`ESTIMATESBASE2020` in the Vintage 2024 county file `co-est2024-alldata.csv`, built from the 2020 Census), the same figure for every year.
- **Counties** are matched by FIPS code (declaration and Public Assistance rows carry one; other rows are matched to the Census county list by name), so independent cities such as Fairfax city, VA stay separate from the county of the same name. **Rank** = position among the state's counties that have matching aid records (tribal areas are not counties, so they are not ranked, but their aid counts toward the state).
- Rows naming places that are not designated areas of the state (e.g. HMA benefiting counties in another state) are left out of state totals and ranks.
- Declarations come from Disaster Declarations Summaries v2 (one row per designated county), counted once per disaster number."""
