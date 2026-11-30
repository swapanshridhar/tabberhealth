"""Results printed as a word: "Negative", "Positive (++)", "Non reactive".

There is no number to hold against a range, so a worded result is judged by
what the test is expected to show. The report's own reference comes first
("Ref: Negative"). Without one, only tests where negative is plainly the
usual answer are judged: autoantibodies, a few infections, a urine strip's
lines. A positive isn't always bad (an Rh positive blood group, immunity after
a vaccine), so a test that isn't known is left unjudged rather than guessed at.
"""

from __future__ import annotations

import re

from . import norm_name

BORDER = re.compile(r"borderline|equivocal|indeterminate|weak(?:ly)?\s*(?:positive|reactive)|\+\s*/\s*-|±", re.I)
NEGATIVE = re.compile(r"negative|\bneg\b|not\s+detected|none\s+detected|non[\s-]*reactive|\babsent\b|\bnil\b|not\s+seen|no\s+growth", re.I)
POSITIVE = re.compile(r"positive|\bpos\b|detected|reactive|\bpresent\b|\+{1,4}|\b[1-4]\s*\+", re.I)

# Tests where negative is the usual answer.
NEGATIVE_USUAL = re.compile(
    r"\banti\b|antibod|anti\s*bod|\bana\b|\bena\b|ds\s*dna|dfs\s*70|\banca\b|scl\s*70|cenp|pcna|nucleosome|histone|\bku\b|\bmi\s*2\b"
    r"|pm\s*scl|jo\s*1|\bss\s*[ab]\b|\bss[ab]\b|\bro\s*(?:52|60)\b|\brnp\b|\bsm\b|ribosomal|\bama\b|mitochondrial|\bccp\b|rheumatoid factor|\bra factor"
    r"|hbs\s*ag|hepatitis b surface antigen|\bhcv\b|\bhiv\b|\bvdrl\b|\brpr\b|\btpha\b|syphilis|malaria|\bns\s*1\b"
    r"|glucose|sugar|protein|albumin|ketone|bilirubin|nitrite|occult|\bblood\b|leu[ck]ocyte esterase|bile salt|bile pigment"
)
# Where a positive is a fact or good news, never something to flag.
NOT_JUDGED = re.compile(
    r"blood group|\brh\b|rhesus|\babo\b|anti\s*hbs\b|surface antibod|\bhav\b|hepatitis a|rubella|measles|mumps|varicella|\bvzv\b"
    r"|tetanus|covid|sars|\bcmv\b|cytomegalo|\bebv\b|epstein|toxoplasm|herpes|\bhsv\b|pregnan|\bhcg\b"
)


def _flat(s: str) -> str:
    return re.sub(r"[^a-z0-9+±/ ]+", " ", norm_name(s)).strip()


def kind(text: str | None) -> str | None:
    """'negative', 'positive' or 'border' for a worded answer; None for anything else."""
    t = (text or "").strip()
    if not t or len(t) > 60:
        return None  # a sentence, not a worded answer
    if BORDER.search(t):
        return "border"
    if NEGATIVE.search(t):
        return "negative"  # before positive: "non reactive" and "not detected" hold the positive words
    if POSITIVE.search(t):
        return "positive"
    return None


def expected(printed: str | None, ref_text: str | None) -> str | None:
    """What this test usually shows: the report's own reference, else what's known of the test."""
    if ref_text:
        kinds = {k for part in re.split(r"[,;]|\bor\b", ref_text) if (k := kind(part))}
        if len(kinds) == 1 and kinds <= {"negative", "positive"}:
            return kinds.pop()
        if kinds:
            return None  # "Negative < 0.9, Positive > 1.1": a scale, not one answer
    name = _flat(printed or "")
    if name and NEGATIVE_USUAL.search(name) and not NOT_JUDGED.search(name):
        return "negative"
    return None


def judge(printed: str | None, value_text: str | None, ref_text: str | None) -> str | None:
    """The flag for a worded result: ok, border or abnormal. None when it can't be told."""
    got = kind(value_text)
    if got is None:
        return None
    want = expected(printed, ref_text)
    if want is None:
        return None
    if got == "border":
        return "border"
    return "ok" if got == want else "abnormal"


_FILLER = {"anti", "antibody", "antibodies", "body", "bodies", "to", "serum", "immunoblot", "the", "test"}


def same_test_key(printed: str) -> str:
    """One key for the ways labs print a worded test's name: "ANTI KU", "Anti-Ku antibodies" and "Antibody to Ku" are one test."""
    words = [w for w in re.split(r"[^a-z0-9]+", norm_name(re.sub(r"\([^)]*\)", " ", printed))) if w and w not in _FILLER]
    return "".join(words) or norm_name(printed)
