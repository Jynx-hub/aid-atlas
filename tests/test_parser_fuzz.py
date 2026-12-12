"""Parser fuzz tests: real-world phrasings, mutations of them, and random junk.

The corpus is phrasing a reporter, student or county official would plausibly type (written
for this test; TASKS.md still plans to collect 60 real questions from people). Fixed seeds keep
the random cases reproducible.
"""

import random

import pytest

from aid_atlas.geo import county_key
from aid_atlas.parser import Intent, parse

# (text, expected intent, expected county or None, expected state or None)
CORPUS = [
    ("How much FEMA aid has Travis County TX received since 2005?", Intent.SUMMARY, "Travis", "TX"),
    ("how much fema money did harris county texas get", Intent.SUMMARY, "Harris", "TX"),
    ("FEMA aid for Galveston County, TX", Intent.SUMMARY, "Galveston", "TX"),
    ("Galveston County TX since 2010", Intent.SUMMARY, "Galveston", "TX"),
    ("What has Fort Bend County gotten from FEMA?", Intent.SUMMARY, "Fort Bend", None),
    ("disaster aid jefferson county, al", Intent.SUMMARY, "Jefferson", "AL"),
    ("Orleans Parish LA", Intent.SUMMARY, "Orleans", "LA"),
    ("Doña Ana County NM", Intent.SUMMARY, "Doña Ana", "NM"),
    ("St. Louis County MO FEMA totals", Intent.SUMMARY, "St. Louis", "MO"),
    ("Kerr County TX: biggest disasters", Intent.SUMMARY, "Kerr", "TX"),
    ("Harris County TX by year", Intent.SUMMARY, "Harris", "TX"),
    ("hi, how much aid did Travis County TX get?", Intent.SUMMARY, "Travis", "TX"),
    ("what about Galveston?", Intent.SUMMARY, "Galveston", None),
    ("how about Nueces County", Intent.SUMMARY, "Nueces", None),
    ("compare Harris", Intent.COMPARE, None, None),
    ("compare it to Bexar County", Intent.COMPARE, None, None),
    ("vs Dallas", Intent.COMPARE, None, None),
    ("compare Travis and Harris", Intent.COMPARE, "Travis", None),
    ("Travis County vs Harris County TX", Intent.COMPARE, "Travis", "TX"),
    ("just Winter Storm Uri", Intent.FILTER, None, None),
    ("only hurricane harvey", Intent.FILTER, None, None),
    ("just DR-4586", Intent.FILTER, None, None),
    ("what about the 2021 freeze?", Intent.FILTER, None, None),
    ("Katrina", Intent.FILTER, None, None),
    ("all disasters", Intent.CLEAR_FILTER, None, None),
    ("remove the filter", Intent.CLEAR_FILTER, None, None),
    ("since 2015", Intent.SUMMARY, None, None),
    ("only public assistance", Intent.SUMMARY, None, None),
    ("just individual assistance please", Intent.SUMMARY, None, None),
    ("by year", Intent.SUMMARY, None, None),
    ("year by year breakdown", Intent.SUMMARY, None, None),
    ("biggest disasters", Intent.SUMMARY, None, None),
    ("which disasters cost the most?", Intent.SUMMARY, None, None),
    ("which Texas county got the most FEMA aid?", Intent.RANKING, None, "TX"),
    ("Which county in Texas received the most aid per person?", Intent.RANKING, None, "TX"),
    ("top 5 per person", Intent.RANKING, None, None),
    ("top 10 counties in Louisiana since 2015", Intent.RANKING, None, "LA"),
    ("which county got the least?", Intent.RANKING, None, None),
    ("sources", Intent.SOURCES, None, None),
    ("where does the data come from?", Intent.SOURCES, None, None),
    ("how do you calculate this", Intent.SOURCES, None, None),
    ("help", Intent.HELP, None, None),
    ("what can you do?", Intent.HELP, None, None),
    ("what can't you do?", Intent.LIMITS, None, None),
    ("any caveats?", Intent.LIMITS, None, None),
    ("hello", Intent.GREETING, None, None),
    ("who are you", Intent.GREETING, None, None),
    ("thanks!", Intent.THANKS, None, None),
    ("reset", Intent.RESET, None, None),
    ("start over", Intent.RESET, None, None),
    ("", Intent.HELP, None, None),
    ("asdfgh", Intent.UNKNOWN, None, None),
]


@pytest.mark.parametrize("text,intent,county,state", CORPUS)
def test_corpus(text, intent, county, state):
    q = parse(text)
    assert q.intent == intent, (text, q)
    if county is not None:
        assert q.county == county, (text, q)
    if state is not None:
        assert q.state == state, (text, q)


def _mutations(text: str, rng: random.Random) -> list[str]:
    out = [text.lower(), text.upper(), f"  {text}  ", text + "?!", text.replace(" ", "  "),
           f"🌪️ {text} 🌀", text + " " + "a" * 200, text.replace("County", "county")]
    if len(text) > 3:  # one swapped pair of letters (a typo)
        i = rng.randrange(len(text) - 1)
        out.append(text[:i] + text[i + 1] + text[i] + text[i + 2:])
        j = rng.randrange(len(text))
        out.append(text[:j] + text[j + 1:])  # one dropped character
    return out


def test_mutations_never_crash_and_keep_counties():
    rng = random.Random(20261212)
    for text, intent, county, _state in CORPUS:
        for variant in _mutations(text, rng):
            q = parse(variant)
            assert isinstance(q.intent, Intent)
            if q.county:
                assert len(q.county) <= 60
        # case and spacing never change which county is meant
        for variant in (text.lower(), f"  {text}  ", text + "?!"):
            if county and intent == Intent.SUMMARY and "County" in text:
                assert county_key(parse(variant).county) == county_key(county), variant


_POOL = ("abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789 .,;:!?'\"-_/\\()[]{}<>*#|`~@$%^&+= "
         "ñéüøçß 中文 العربية 🌪️🌀 \t\n County Parish TX LA since compare just top per person 2021 DR-")


def test_random_junk_never_crashes_the_engine(atlas):
    rng = random.Random(42)
    words = _POOL.split(" ")
    for i in range(300):
        if i % 2:
            text = "".join(rng.choice(_POOL) for _ in range(rng.randrange(0, 120)))
        else:
            text = " ".join(rng.choice(words) for _ in range(rng.randrange(1, 25)))
        reply = atlas.respond(f"fuzz{i % 7}", text)
        assert isinstance(reply, str) and reply.strip(), repr(text)
        assert len(reply) < 8000, repr(text)
        assert "Traceback" not in reply


def test_corpus_mutations_through_the_engine(atlas):
    rng = random.Random(7)
    for n, (text, _intent, _county, _state) in enumerate(CORPUS):
        for variant in _mutations(text, rng)[:4]:
            reply = atlas.respond(f"m{n}", variant)
            assert isinstance(reply, str) and reply.strip()
            assert "Traceback" not in reply
