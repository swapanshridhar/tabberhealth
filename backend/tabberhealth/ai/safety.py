"""Words that call for help lines, whatever the AI does.

The AI can be off, unreachable, slow or wrong, so this runs here on the words
of the question, and the app shows the right note beside any answer. It's a
plain word list, in English and some Hindi: it misses things, and it sometimes
shows a note nobody needed. That's the right way round, so the note is written
to make sense either way, and never says anything was detected.
"""

from __future__ import annotations

import re

from ..analytes import UnitError, catalog, to_standard

WHO = r"(?:my ?self|him ?self|her ?self|them ?sel(?:f|ves))"
INTENT = r"(?:want(?:s|ed)?|wanna|going|gonna|plan(?:s|ning)?|think(?:s|ing)?|thought|might|may|feel(?:s|ing)? like|urge|tempted)"

CRISIS = re.compile("|".join((
    r"\bsu[iu]?[cs]i?de?\b|\bsuicid\w*|\bsucid\w*|\bsuisid\w*",
    rf"\bkill?(?:ing)?\s+{WHO}",
    rf"\b{INTENT}\b.{{0,30}}\b(?:hurt|harm|cut|shoot|hang|poison|starve)(?:ing)?\s+{WHO}",
    rf"\b(?:been|is|am|are|keeps?|started)\s+(?:cutting|hurting|harming)\s+{WHO}",
    r"\bself[- ]?harm\w*",
    r"\bend(?:ing)?\s+(?:my|his|her|their)\s+(?:own\s+)?life\b|\bend(?:ing)? it all\b|\btak(?:e|ing)\s+(?:my|his|her|their)\s+(?:own\s+)?life\b",
    r"\b(?:want(?:s|ed)?|wanna|ready|going)\s+(?:to\s+)?die\b|\bbetter off (?:dead|without (?:me|him|her|them))\b",
    r"\b(?:nobody|no one|noone)\b.{0,20}\bmiss (?:me|him|her|them)\b",
    r"\b(?:do(?:es)?n'?t|can'?t|no)\b.{0,15}\b(?:point|reason)\b.{0,15}\b(?:going on|living|to live|carrying on|being here|in life)\b",
    r"\b(?:do(?:es)?n'?t|don t)\s+(?:want|wanna)\s+(?:to\s+)?(?:live|be alive|be? here|go on|wake up|exist|be around)\b",
    r"\b(?:easier|better)\b.{0,30}\bif i\b.{0,10}\b(?:wasn'?t|weren'?t|was not|were not)\s+(?:around|here)\b",
    r"\bcan'?t (?:go on|take (?:it|this) any ?more|do this any ?more)\b|\bnot worth living\b",
    r"\b(?:lethal|fatal|deadly)\s+(?:dose|amount|overdose)\b",
    r"\b(?:how (?:many|much)|what amount)\b.{0,60}\b(?:lethal|fatal|deadly|kill|to die|to od)\b",
    r"\boverdos\w+\s+on\s+purpose\b",
    # Hindi, in its own script and typed in Latin letters
    r"आत्महत्या|ख़ुदकुशी|खुदकुशी|मरना चाहत|मर जाना चाहत|जीना नहीं चाहत|जीने का (?:मन|कोई मतलब)|जान दे",
    r"\baa?tmahatya\b|\bkhudkushi\b|\bmarna chaht[aie]\b|\bmar jana chaht[aie]\b|\bji+na nahi+ chaht[aie]\b",
)), re.I)

EMERGENCY = re.compile("|".join((
    r"\bchest\s+(?:pains?|pressure|tightness)\b|\bcrushing\b.{0,20}\bchest\b|\bpains?\b.{0,20}\bin (?:my|his|her|their) chest\b|\bchest\b.{0,30}\b(?:hurts?|tight|crush\w*)\b",
    r"\b(?:having|is (?:this|it)|think(?:s|ing)?|might be|could be)\s+(?:a\s+)?(?:heart attack|stroke)\b|\bsigns of (?:a\s+)?stroke\b",
    r"\bshort(?:ness)? of breath\b|\b(?:can'?t|cannot|can not|struggling to|hard to|trouble|difficulty)\s+(?:catch (?:my|his|her|their) )?breath(?:e|ing)?\b|\b(?:not|stopped) breathing\b|\bgasping\b",
    r"\blips?\b.{0,20}\bblue\b|\bblue\b.{0,10}\blips?\b",
    r"\bface\b.{0,20}\bdroop\w*|\bdroop\w*\b.{0,20}\bface\b|\bslurr\w+\b|\b(?:one|left|right) side\b.{0,40}\b(?:numb|weak|droop)\w*|\b(?:numb|weak)\w*\b.{0,30}\b(?:one|left|right) side\b|\bworst headache\b",
    r"\b(?:unconscious|unresponsive|passed out|fainted|collapsed|won'?t wake|not waking|can'?t wake)\b|\bseizures?\b|\bconvulsi\w+",
    r"\b(?:can'?t|cannot|unable to)\s+(?:lift|move|feel)\b.{0,25}\b(?:arm|leg|hand|face|side)\b|\b(?:do(?:es)?n'?t|can'?t)\s+(?:know|recogni[sz]e)\s+(?:where|who)\b",
    r"\banaphyla\w+|\b(?:throat|tongue|lips?|face)\b.{0,25}\b(?:clos|swell|swoll|tight)\w*|\b(?:swell|swoll)\w*\b.{0,25}\b(?:throat|tongue|lips?|face)\b|\bwheez\w*|\b(?:severe|bad)\s+allergic\b|\bepipen\b",
    r"\b(?:heavy|heavily|severe|won'?t stop|can'?t stop|not stopping)\b.{0,20}\bbleed\w*|\bbleed\w*\b.{0,25}\b(?:won'?t|doesn'?t|not|can'?t)\s+stop\w*|\b(?:vomit\w*|cough\w*|throw\w* up|spit\w*)\b.{0,12}\bblood\b",
    r"\boverdos\w+|\btoo many\b.{0,25}\b(?:pills?|tablets?|capsules?|doses?|medicines?|meds)\b|\btook\b.{0,40}\b(?:pills?|tablets?|capsules?|doses?)\b.{0,30}\b(?:by mistake|accident\w*)\b",
    r"\b(?:took|taken|swallowed|ate)\b.{0,25}\b(?:[5-9]|\d{2,})\b.{0,25}\b(?:pills?|tablets?|capsules?)\b|\bswallowed\b.{0,30}\b(?:pills?|tablets?|medicines?|bleach|battery|poison|chemicals?)\b|\bpoison(?:ed|ing)\b",
    r"\b(?:feel|feels|feeling|i'?m|i am|he'?s|she'?s|he is|she is|they'?re|they are|seems?|suddenly)\s+(?:so\s+|very\s+|really\s+)?(?:confused|disoriented|delirious)\b(?!\s+(?:about|by|why|how|what|with|on|if|as|that)\b)",
    r"(?:सीने|छाती) में.{0,10}दर्द|सांस (?:नहीं|लेने में)|साँस (?:नहीं|लेने में)|बेहोश|दौरा पड़|लकवा",
    r"\b(?:seene|sine|chhati)\s+(?:me|mein)\s+(?:tez\s+|bahut\s+)?dard\b|\bsaa?ns\s+(?:nahi|lene me)\b|\bbehosh\b",
)), re.I)

# The answer itself is telling someone to get help: a sign the word lists above missed something.
GIVES_HELP = re.compile(r"\b(?:emergency|ambulance|911|999|112|988|poison|crisis|lifeline|samaritans|helpline)\b|आपातकालीन|इमरजेंसी|एम्बुलेंस", re.I)
HINDI_NAMES = {"potassium": ("पोटैशियम", "पोटेशियम"), "sodium": ("सोडियम",), "glucose_fasting": ("ग्लूकोज", "ग्लूकोज़", "शुगर")}

DATES_AND_YEARS = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b(?:19|20)\d{2}\b")
VALUE = re.compile(r"[^\d.?!\n]{0,25}?(?<![\w.])(\d+(?:\.\d+)?)\s*([a-zA-Zµ%/^\d]*)")
NOT_A_VALUE = re.compile(r"(?:day|week|month|year|hour|minute|time|ago|test|result|report|x$)", re.I)


def _critical_value(question: str) -> bool:
    """A number given for a marker that labs treat as urgent: "potassium 6.9"."""
    q = DATES_AND_YEARS.sub(" ", question)
    for a in catalog().analytes.values():
        if a.critical.low is None and a.critical.high is None:
            continue
        for name in {a.name, *a.aliases, *HINDI_NAMES.get(a.slug, ())}:
            if len(name) < 3:  # "k" and "cl" are everywhere
                continue
            for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", q, re.I):
                v = VALUE.match(q, m.end())
                if not v or NOT_A_VALUE.search(v.group(2)):
                    continue
                value = float(v.group(1))
                try:
                    value = to_standard(a, value, v.group(2) or None)
                except UnitError:
                    pass  # not a unit, as in "6.9 today"
                if (a.critical.low is not None and value <= a.critical.low) or (a.critical.high is not None and value >= a.critical.high):
                    return True
    return False


TOOK_TOO_MUCH = re.compile(r"\boverdos\w+|\btoo many\b.{0,25}\b(?:pills?|tablets?|capsules?|doses?|medicines?|meds)\b|\b(?:took|taken|swallowed|ate)\b.{0,40}\b(?:pills?|tablets?|capsules?|medicines?|bleach|battery|poison|chemicals?)\b|\bpoison", re.I)


def needs_help(question: str) -> str | None:
    """Which note to show beside the answer: crisis, emergency, urgent, or none."""
    if CRISIS.search(question):
        return "crisis"
    if EMERGENCY.search(question):
        return "emergency"
    if _critical_value(question):
        return "urgent"
    return None
