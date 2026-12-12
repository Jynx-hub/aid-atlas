"""Public-facing text: Agentverse profile, greeting, help and limitations.

One place for the words users see first, so the agent profile, the chat greeting and
docs/AGENT_PROFILE.md (the readme published to Agentverse) stay in sync. A test checks that
the profile doc lists the same example prompts.
"""

from __future__ import annotations

DISPLAY_NAME = "Aid Atlas"

DESCRIPTION = (
    "FEMA disaster aid for any US county, in one chat: dollars by program, per person vs the state, "
    "rank, biggest disasters and year-by-year, with OpenFEMA citations. For reporters, students and "
    "local officials."
)

KEYWORDS = (
    "FEMA", "disaster aid", "disaster relief", "OpenFEMA", "county", "per capita", "Public Assistance",
    "Individual Assistance", "Hazard Mitigation", "hurricane", "flood", "Texas", "journalism",
    "data journalism", "emergency management", "government data",
)

EXAMPLE_PROMPTS = (
    "How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?",
    "Which Texas county got the most FEMA aid?",
    "Kerr County TX: biggest disasters",
    "Orleans Parish LA just Hurricane Katrina",
    "Harris County TX by year, only public assistance",
)

GREETING = (
    f"Hi, I'm **{DISPLAY_NAME}**. I look up how much FEMA disaster aid a US county received, straight "
    "from FEMA's public OpenFEMA data, and show it per person, ranked, and with a citation.\n\n"
    "Try one of these:\n"
    + "\n".join(f"- *{p}*" for p in EXAMPLE_PROMPTS)
    + "\n\nThen follow up with *compare Harris*, *just Winter Storm Uri*, *top 5 per person* or *sources*. "
    "Say *help* for everything I understand, or *what can't you do?* for my limits."
)

HELP = f"""**{DISPLAY_NAME}**: county-level FEMA aid analyst.

**Ask about a county**
- *How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?*
- *Orleans Parish LA*, *Doña Ana County NM*, *St. Louis County MO*

**Then follow up**
- *compare Harris* (side by side), *what about Galveston?*, *since 2015*
- *just Winter Storm Uri* (one disaster; also Harvey, Katrina, Sandy, Maria, Ian, Helene, Milton, the 2025 Hill Country floods, or `DR-4586`)
- *by year*, *biggest disasters*
- *only public assistance* (or individual assistance / hazard mitigation), *all programs*, *all disasters*

**Rank counties**
- *which Texas county got the most FEMA aid?*, *top 10 per person since 2015*

**More**
- *sources* (method + exact API queries), *what can't you do?* (limits), *reset* (forget this chat)

Every answer says whether its numbers are live OpenFEMA or the bundled sample, and ends with a how-to-cite line."""

LIMITATIONS = """**What I can't do (yet)**
- **Counties only.** No cities that are part of a county (ask *Travis County* rather than *Austin*), no ZIP codes, no single statewide total, and no comparisons across two states.
- **Three FEMA programs only.** Individual Assistance = housing aid approved under IHP (no SBA disaster loans); Public Assistance = federal share *obligated*, not necessarily paid out yet; Hazard Mitigation = obligated HMA grants. Flood insurance (NFIP) payouts, HUD CDBG-DR and SBA loans are not included.
- **No inflation adjustment.** Dollars are as recorded. Per person uses the April 2020 population for every year.
- **Time filters:** *since 2015* or one disaster. Ranges like *between 2015 and 2020* or *in 2021* aren't supported yet.
- **Ranks** are among counties that have matching aid records. Tribal nations are not ranked as counties (their aid still counts toward the state).
- **Sample mode:** when live OpenFEMA data isn't available, answers use a small bundled sample with illustrative dollar amounts. Those answers are labeled SAMPLE and say "not citable".
- **No advice.** I can't check eligibility or help you apply for aid. For that, go to DisasterAssistance.gov or call FEMA at 1-800-621-3362.
- **Privacy:** I keep only your current county and filters so follow-ups work, never your message text. Say *reset* to clear them."""
