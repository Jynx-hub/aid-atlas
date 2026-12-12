# Aid Atlas

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

**How much FEMA disaster aid did your county get?** Aid Atlas answers in one chat message,
straight from FEMA's public OpenFEMA data: dollars by program, per person compared with the
state, the county's rank, its biggest disasters and a year-by-year view, with a line you can
paste into a story or paper to cite the source.

Built for **reporters** checking a number on deadline, **students** writing about disasters and
public money, and **local officials and emergency managers** comparing their county with peers.

## Try it

- *How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?*
- *Which Texas county got the most FEMA aid?*
- *Kerr County TX: biggest disasters*
- *Orleans Parish LA just Hurricane Katrina*
- *Harris County TX by year, only public assistance*

Then keep going in the same chat. Aid Atlas remembers the county you're on:

| Say | You get |
|---|---|
| *compare Harris* | a side-by-side table and who got more per person |
| *just Winter Storm Uri* | one disaster only (also Harvey, Katrina, Sandy, Maria, Ian, Helene, Milton, the 2025 Hill Country floods, or a number like `DR-4586`) |
| *by year* / *biggest disasters* | the county's dollars by year, or its top 5 disasters |
| *only public assistance* | one program (individual assistance, public assistance, hazard mitigation); *all programs* to undo |
| *top 5 per person* | a statewide ranking |
| *sources* | the method and the exact OpenFEMA API queries |
| *what can't you do?* | the limits, in plain words |
| *reset* | forget this conversation |

## What an answer looks like

> **Travis County received $286.1M in FEMA aid since 2005: $222 per person vs $1,087 for Texas (0.20x), #10 of 254 Texas counties with aid.**
>
> | Program | Amount |
> |---|---:|
> | Individual Assistance (IHP approved) | $22.5M |
> | Public Assistance (federal share obligated) | $213.1M |
> | Hazard Mitigation (HMA obligated) | $50.5M |
> | **Total** | **$286.1M** |
>
> *How to cite: FEMA, OpenFEMA Disaster Declarations Summaries v2; Housing Assistance Owners & Renters v2; Public Assistance Funded Projects Details v2; HMA Subapplications v2, retrieved 2026-12-12; analysis by Aid Atlas.*

(Live OpenFEMA figures as of 2026-12-12; your answer uses the data on the day you ask.)

## Where the numbers come from

- **FEMA OpenFEMA** (public, no login): Disaster Declarations Summaries, Housing Assistance
  Owners and Renters (Individual Assistance), Public Assistance Funded Projects Details, and HMA
  Subapplications (Hazard Mitigation).
- **Population:** U.S. Census Bureau, April 1, 2020 population base, for every county.
- The numbers are computed by plain code, not by an AI model, so they are the same every time
  you ask. If live data can't be reached, Aid Atlas says so and labels any sample figures
  **SAMPLE** and "not citable".

## Limits

Counties only (not cities inside a county or ZIP codes); three FEMA programs (no SBA loans, flood
insurance or HUD grants); dollars are not adjusted for inflation; per person uses 2020 population.
Aid Atlas can't check eligibility or help you apply: use DisasterAssistance.gov or call FEMA at
1-800-621-3362. It keeps only your current county and filters (never your message text) so that
follow-ups work.

Source code and method: see the project README.
