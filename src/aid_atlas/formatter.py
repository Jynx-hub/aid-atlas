"""Markdown rendering for chat replies (ASI:One renders markdown)."""

from __future__ import annotations

from .analysis import CountySummary
from .geo import state_name
from .models import PROGRAM_LABELS, PROGRAMS, DatasetProvenance, Declaration
from .openfema import DATASETS, DISASTER_PAGE_URL

SAMPLE_BANNER = (
    "> **SAMPLE DATA:** some or all numbers below come from the bundled illustrative sample, "
    "not real FEMA totals. Turn off offline mode to fetch live OpenFEMA data."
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


def _n(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def _tag(provs: list[DatasetProvenance]) -> str:
    if not provs:
        return ""
    if all(p.is_sample for p in provs):
        return " _(sample)_"
    if any(p.is_sample for p in provs):
        return " _(partly sample)_"
    return " _(live)_"


def _decl_line(d: Declaration) -> str:
    return (f"[{d.fema_id}]({DISASTER_PAGE_URL.format(number=d.disaster_number)}) "
            f"{d.title.title()} ({d.declaration_date.isoformat()})")


def _rank_line(s: CountySummary) -> str:
    st = state_name(s.state)
    if s.rank is None:
        return f"- **Rank:** n/a (no matching aid records for {s.county} County)"
    scope = f"{s.rank_of} {st} counties with aid in the dataset"
    if s.provenance and all(p.is_sample for p in s.provenance.values()):
        scope = f"{s.rank_of} counties in the bundled sample (illustrative; real Texas has 254)"
    return f"- **Rank:** #{s.rank} of {scope}"


def render_summary(s: CountySummary) -> str:
    st = state_name(s.state)
    lines = [f"### {s.county} County, {s.state}: FEMA aid {s.filters.describe()}", ""]
    if any(p.is_sample for p in s.provenance.values()):
        lines += [SAMPLE_BANNER, ""]
    lines += ["| Program | Amount |", "|---|---:|"]
    for p in PROGRAMS:
        lines.append(f"| {PROGRAM_LABELS[p]}{_tag(s.program_provenance(p))} | {money(s.by_program[p])} |")
    lines.append(f"| **Total** | **{money(s.total)}** |")
    lines.append("")

    noun = "disaster" if s.filters.disaster else "declaration"
    lines.append(
        f"- **Declarations:** {_n(len(s.declarations), noun)} "
        f"({_n(s.n_major, 'major disaster')}, {_n(s.n_emergency, 'emergency', 'emergencies')}"
        + (f", {_n(s.n_fire, 'fire management declaration')}" if s.n_fire else "") + ")"
    )
    if s.per_capita is not None:
        cmp = ""
        if s.per_capita_ratio is not None:
            cmp = f" vs {st} {per_person(s.state_per_capita)} (**{ratio(s.per_capita_ratio)}** the state rate)"
        lines.append(f"- **Per person:** {per_person(s.per_capita)}{cmp}")
    else:
        lines.append("- **Per person:** n/a (no population figure for this county in the bundled table)")
    lines.append(_rank_line(s))
    if s.latest:
        lines.append(f"- **Latest declaration:** {_decl_line(s.latest)}")
    if s.undated_excluded > 0:
        lines.append(f"- _Note: {money(s.undated_excluded)} in records with no date was left out._")
    if s.unmatched_excluded > 0:
        lines.append(f"- _Note: {money(s.unmatched_excluded)} statewide in records naming places that aren't "
                     f"designated {st} counties (e.g. other states) was left out of state totals and rank._")
    lines += ["", provenance_block(s), "", sources_block(s)]
    return "\n".join(lines)


def render_comparison(summaries: list[CountySummary]) -> str:
    first = summaries[0]
    st = state_name(first.state)
    names = " vs ".join(f"{s.county} County" for s in summaries)
    lines = [f"### {names}, {first.state}: FEMA aid {first.filters.describe()}", ""]
    if any(p.is_sample for s in summaries for p in s.provenance.values()):
        lines += [SAMPLE_BANNER, ""]
    lines.append("| | " + " | ".join(s.county for s in summaries) + " |")
    lines.append("|---|" + "---:|" * len(summaries))
    for p in PROGRAMS:
        lines.append(f"| {PROGRAM_LABELS[p]}{_tag(first.program_provenance(p))} | "
                     + " | ".join(money(s.by_program[p]) for s in summaries) + " |")
    lines.append("| **Total** | " + " | ".join(f"**{money(s.total)}**" for s in summaries) + " |")
    lines.append("| Per person | " + " | ".join(per_person(s.per_capita) for s in summaries) + " |")
    lines.append("| x state per-person rate | "
                 + " | ".join(ratio(s.per_capita_ratio) for s in summaries)
                 + " |")
    lines.append("| Declarations (DR/EM) | "
                 + " | ".join(f"{len(s.declarations)} ({s.n_major}/{s.n_emergency})" for s in summaries) + " |")
    lines.append("| Rank in dataset | "
                 + " | ".join(f"#{s.rank} of {s.rank_of}" if s.rank else "n/a" for s in summaries) + " |")
    lines.append("")
    lines.append(f"- **{st} per person:** {per_person(first.state_per_capita)} "
                 f"({money(first.state_total)} statewide incl. statewide-only projects)")
    a, b = summaries[0], summaries[1]
    if a.per_capita and b.per_capita:
        hi, lo = (a, b) if a.per_capita >= b.per_capita else (b, a)
        lines.append(f"- **Takeaway:** {hi.county} received {hi.per_capita / lo.per_capita:.1f}x as much per "
                     f"person as {lo.county}; in total dollars {_bigger(a, b)}.")
    for s in summaries:
        if s.latest:
            lines.append(f"- **Latest for {s.county}:** {_decl_line(s.latest)}")
    lines += ["", provenance_block(first), "", sources_block(first)]
    return "\n".join(lines)


def _bigger(a: CountySummary, b: CountySummary) -> str:
    if a.total == b.total:
        return "they are equal"
    hi, lo = (a, b) if a.total > b.total else (b, a)
    if lo.total == 0:
        return f"{hi.county} got {money(hi.total)} and {lo.county} none"
    return f"{hi.county} got {hi.total / lo.total:.1f}x as much ({money(hi.total)} vs {money(lo.total)})"


def provenance_block(s: CountySummary) -> str:
    lines = ["**Data provenance**"]
    labels = {p.label() for p in s.provenance.values()}
    if len(labels) == 1:
        lines.append(f"- All five OpenFEMA datasets: {labels.pop()}")
    else:
        for key, p in s.provenance.items():
            lines.append(f"- {DATASETS[key].title}: {p.label()}")
    if s.population_source:
        lines.append(f"- Population: {s.population_source}")
    return "\n".join(lines)


def sources_block(s: CountySummary | None = None) -> str:
    lines = ["**Sources**"]
    for key, ep in DATASETS.items():
        extra = ""
        if s and key in s.provenance and s.provenance[key].query_url:
            extra = f" ([API query used]({s.provenance[key].query_url}))"
        lines.append(f"- [{ep.title}]({ep.docs_url}){extra}")
    return "\n".join(lines)


METHODOLOGY = """**How Aid Atlas counts dollars**
- **Individual Assistance** = `totalApprovedIhpAmount` from Housing Assistance Owners v2 + Renters v2 (IHP only; SBA loans and other IA are not included).
- **Public Assistance** = `federalShareObligated` from Public Assistance Funded Projects Details v2. Projects tagged "Statewide" count toward the state total but no county.
- **Hazard Mitigation** = `totalObligatedAmount` (else `federalShareAmount`) from HMA Subapplications v2. Pending, withdrawn, denied or not-selected subapplications are left out; multi-county subapplications are split evenly.
- **Years** come from the declaration date (PA), fiscal year (HMA) or the disaster's declaration date (housing).
- **Per person** = dollars / 2020 Census population (bundled table). **Rank** = position among the state's counties that have matching aid records.
- Declarations come from Disaster Declarations Summaries v2 (one row per designated county), counted once per disaster number."""
