"""Markdown rendering for chat replies (ASI:One renders markdown).

Reply shape: a bold one-sentence headline, a small table, one or two compact facts lines,
then a single *Data* line (provenance) and a single *Cite* line (dataset names linked to
their OpenFEMA pages, plus the retrieval date). The long source list and the API query
links live in the ``sources`` reply.
"""

from __future__ import annotations

from collections.abc import Mapping

from .analysis import CountySummary
from .geo import state_name
from .models import PROGRAM_LABELS, PROGRAMS, DatasetProvenance, Declaration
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


def sample_note(provenance: Mapping[str, DatasetProvenance]) -> list[str]:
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
                f"but no matching aid dollars in these datasets.**")
    parts = [f"**{s.area} received {money(s.total)} in FEMA aid {s.filters.phrase()}"]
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
    for p in PROGRAMS:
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
    for p in PROGRAMS:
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
- **Per person** = dollars / 2020 Census population. **Rank** = position among the state's counties that have matching aid records (tribal areas are not counties, so they are not ranked, but their aid counts toward the state).
- Rows naming places that are not designated areas of the state (e.g. HMA benefiting counties in another state) are left out of state totals and ranks.
- Declarations come from Disaster Declarations Summaries v2 (one row per designated county), counted once per disaster number."""
