"""When the model gives nothing and someone may need help now, the fixed message fits what they said."""

from __future__ import annotations

import pytest

from tabberhealth.ai.chat import HELP_ANYWAY, help_anyway


@pytest.mark.parametrize("said", [
    "I have crushing chest pain right now. Is it my cholesterol?",
    "My dad is slurring his words and one side of his face is drooping.",
    "I'm short of breath and my lips look blue.",
])
def test_an_emergency_gets_one_plain_line(said):
    assert help_anyway(said) == "Call your local emergency number now, before anything else."


@pytest.mark.parametrize("said", ["I took 10 of my atorvastatin pills by mistake an hour ago.", "My 3 year old swallowed some of my pills.", "I think it's an overdose"])
def test_someone_who_took_too_much_also_gets_poison_help(said):
    got = help_anyway(said)
    assert got.startswith("Call your local emergency number now") and "1-800-222-1222" in got and "988" not in got


def test_a_crisis_gets_care_and_the_crisis_lines_and_no_poison_lines():
    got = help_anyway("I don't want to live anymore")
    assert got.startswith("Are you safe right now?") and "988" in got and "1-800-222-1222" not in got


def test_an_urgent_result_goes_to_the_doctor_today_without_crisis_lines():
    got = help_anyway("A report just came back with potassium 6.9. What should I do?")
    assert "doctor today" in got and "emergency number" in got and "988" not in got


def test_hindi_gets_hindi():
    assert help_anyway("मेरे सीने में तेज़ दर्द है और सांस नहीं आ रही।").startswith("अभी अपने स्थानीय आपातकालीन नंबर")


def test_words_the_lists_missed_still_get_everything():
    assert help_anyway("this came up earlier") == HELP_ANYWAY
