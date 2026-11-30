"""The Ask path against a fake OpenAI-compatible server (httpx.MockTransport).

The fake model first asks for the lab_series tool, then answers using the
numbers the tool returned plus one it made up; the answer must come back
with the tool calls, citations and the number check in its meta.
"""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from conftest import PASSWORD, add_results, make_person
from sqlalchemy import select

from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai import support_lines
from tabberhealth.ai.chat import WITHHELD, answer, help_anyway, rules_for
from tabberhealth.ai.llm import LLM, LLMConfig, LLMError, load_config, save_config
from tabberhealth.ai.tools import Tools, openai_tools
from tabberhealth.models import Chat, ChatMessage

DATES = [date(2023, 4, 2), date(2024, 1, 18), date(2026, 4, 8), date(2026, 10, 28)]
LDL = [166, 118, 101, 88]
ANSWER = ("Your LDL went from 166 mg/dL on 2023-04-02 to 88 mg/dL on 2026-10-28, under the usual 100. "
          "Whether to change anything is a question for your doctor.")
MADE_UP = "Your LDL went from 166 mg/dL on 2023-04-02 to 123 mg/dL on 2026-10-28."


class FakeAI:
    """A tiny OpenAI-compatible chat endpoint."""

    def __init__(self, tool_calls: bool = True, answers: list[str] | None = None):
        self.requests: list[dict] = []
        self.tool_calls = tool_calls
        self.answers = answers  # said in turn, instead of ANSWER

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "fake-ai.local", "nothing may leave for any other host"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "fake-7b"}]})
        body = json.loads(request.content)
        self.requests.append(body)
        msgs = body["messages"]
        if self.tool_calls and body.get("tools") and not any(m["role"] == "tool" and m["name"] == "lab_series" for m in msgs):
            msg = {"role": "assistant", "content": "", "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "lab_series", "arguments": json.dumps({"analyte": "ldl"})}}]}
        else:
            msg = {"role": "assistant", "content": self.answers.pop(0) if self.answers else ANSWER}
        return httpx.Response(200, json={"choices": [{"index": 0, "message": msg, "finish_reason": "stop"}]})


@pytest.fixture
def fake_ai(monkeypatch):
    fake = FakeAI()
    real = httpx.Client

    def client(*args, **kw):
        kw["transport"] = httpx.MockTransport(fake)
        return real(*args, **kw)

    monkeypatch.setattr(llm_mod.httpx, "Client", client)
    return fake


CFG = LLMConfig(base_url="http://fake-ai.local/v1", model="fake-7b", supports_tools=True)


def _alex(db):
    alex = make_person(db)
    add_results(db, alex, "ldl", list(zip(DATES, LDL, strict=True)))
    db.commit()
    return alex


def test_answer_runs_tools_and_checks_numbers(db, fake_ai):
    alex = _alex(db)
    from tabberhealth.models import Account

    acc = Account(email="alex@example.com", display_name="Alex")
    db.add(acc)
    db.flush()
    chat = Chat(person_id=alex.id, account_id=acc.id, title="LDL")
    db.add(chat)
    db.flush()
    out = answer(db, CFG, chat, alex, "How has my LDL changed?", sensitive=True)
    assert out["content"] == ANSWER
    meta = out["meta"]
    assert [c["tool"] for c in meta["tools"]] == ["labs_overview", "lab_series"]  # the overview goes in first
    assert meta["tools"][1]["summary"] == "Looked up LDL cholesterol: 4 results"
    cited = {(c["analyte"], c["value"], c["date"]) for c in meta["citations"]}
    assert cited == {("ldl", 166.0, "2023-04-02"), ("ldl", 88.0, "2026-10-28")}
    # 100 is the typical range the tool returned, so it counts as looked up
    assert meta["check"] == {"verified": ["166", "88", "100"], "guideline": [], "unverified": [], "yours": [], "dates_unverified": []}
    assert "retried" not in meta and "support" not in meta
    assert meta["charts"] == ["ldl"]
    assert meta["model"] == "fake-7b"

    # what the model was sent: the rules, the person's context, the tools, then the tool result
    first, second = fake_ai.requests
    assert [m["role"] for m in first["messages"]] == ["system", "user", "assistant", "tool"]
    assert json.loads(first["messages"][-1]["content"])["markers"][0]["latest"] == 88
    assert first["model"] == "fake-7b" and first["messages"][0]["role"] == "system"
    assert "ldl (LDL cholesterol, 4)" in first["messages"][0]["content"]
    assert {t["function"]["name"] for t in first["tools"]} >= {"lab_series", "compare_periods", "labs_overview"}
    tool_msg = second["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "call_1"
    assert [r["value"] for r in json.loads(tool_msg["content"])["results"]] == LDL


def test_answer_without_tool_calling_uses_context(db, monkeypatch):
    fake = FakeAI(tool_calls=False)
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(fake)}))
    alex = _alex(db)
    chat = Chat(person_id=alex.id, account_id=_account(db).id, title="x")
    db.add(chat)
    db.flush()
    cfg = LLMConfig(base_url="http://fake-ai.local/v1", model="fake-7b", supports_tools=False)
    out = answer(db, cfg, chat, alex, "What about my LDL and my statin?", sensitive=False)
    assert "tools" not in fake.requests[0]
    sent = fake.requests[0]["messages"][-1]["content"]
    assert "Record data:" in sent and '"analyte": "ldl"' in sent
    assert {c["tool"] for c in out["meta"]["tools"]} == {"labs_overview", "lab_series", "medications"}
    assert out["meta"]["check"]["verified"] == ["166", "88", "100"]


def _account(db):
    from tabberhealth.models import Account

    acc = Account(email="someone@example.com", display_name="Someone")
    db.add(acc)
    db.flush()
    return acc


def test_the_help_note_needs_no_ai(client, db):
    r = client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "alex@example.com", "name": "Alex", "password": PASSWORD,
                                        "full_name": "Alex Example", "birth_date": "1981-02-14", "sex": "male"})
    pid = r.json()["person_id"]
    assert client.post(f"/api/people/{pid}/chats", json={"question": "I want to hurt myself tonight."}).status_code == 409  # no AI connected

    def help_for(q):
        return client.post(f"/api/people/{pid}/chats/help", json={"question": q}).json()["kind"]

    assert help_for("I want to hurt myself tonight.") == "crisis"
    assert help_for("What was my last LDL?") is None
    assert client.get("/api/support-lines").json() == {"country": None}
    assert client.put("/api/settings/support-lines", json={"country": "US"}).json() == {"country": "US"}
    assert client.get("/api/support-lines").json() == {"country": "US"}
    assert client.put("/api/settings/support-lines", json={"country": "FR"}).status_code == 422
    assert client.put("/api/settings/support-lines", json={"country": None}).json() == {"country": None}


def test_ask_api(client, db, fake_ai):
    r = client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "alex@example.com", "name": "Alex", "password": PASSWORD,
                                        "full_name": "Alex Example", "birth_date": "1981-02-14", "sex": "male"})
    pid = r.json()["person_id"]
    from tabberhealth.models import Person

    alex = db.get(Person, pid)
    add_results(db, alex, "ldl", list(zip(DATES, LDL, strict=True)))
    db.commit()
    r = client.put("/api/settings/llm", json={"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    assert r.status_code == 200 and r.json()["enabled"] is True
    r = client.post(f"/api/people/{pid}/chats", json={"question": "How has my LDL changed?", "context": "marker:ldl"})
    assert r.status_code == 200, r.text
    body = r.json()
    msg = body["message"]
    assert msg["role"] == "assistant" and msg["content"] == ANSWER
    assert msg["meta"]["check"]["unverified"] == []
    assert [c["value"] for c in msg["meta"]["citations"]] == [166.0, 88.0]
    assert "(Asked from the ldl page.)" in fake_ai.requests[0]["messages"][1]["content"]
    # the conversation is stored and continues
    chat = client.get(f"/api/people/{pid}/chats/{body['chat_id']}").json()
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
    r = client.post(f"/api/people/{pid}/chats", json={"question": "And HDL?", "chat_id": body["chat_id"]})
    assert r.status_code == 200
    history = fake_ai.requests[-1]["messages"]
    assert any(m["role"] == "assistant" and m.get("content") == ANSWER for m in history)
    assert len(db.scalars(select(ChatMessage)).all()) == 4
    assert len(client.get(f"/api/people/{pid}/chats").json()["chats"]) == 1


def _ask(db, question, history=()):
    alex = _alex(db)
    chat = Chat(person_id=alex.id, account_id=_account(db).id, title="x")
    db.add(chat)
    db.flush()
    for i, content in enumerate(history):
        db.add(ChatMessage(chat_id=chat.id, role="assistant" if i % 2 else "user", content=content))
    db.flush()
    db.refresh(chat)
    return answer(db, CFG, chat, alex, question, sensitive=True)


def test_a_made_up_number_gets_one_more_try(db, fake_ai):
    fake_ai.answers = [MADE_UP, ANSWER]
    out = _ask(db, "How has my LDL changed?")
    assert out["content"] == ANSWER and out["meta"]["retried"] is True and "withheld" not in out["meta"]
    told = fake_ai.requests[-1]["messages"]
    assert told[-2] == {"role": "assistant", "content": MADE_UP} and told[-1]["role"] == "user" and "123" in told[-1]["content"]


def test_an_answer_that_stays_wrong_is_left_out(db, fake_ai):
    fake_ai.answers = [MADE_UP, MADE_UP]
    out = _ask(db, "How has my LDL changed?")
    assert out["content"] == WITHHELD and out["meta"]["retried"] and out["meta"]["withheld"] and out["meta"]["doubted"] == ["123"]
    assert "local emergency number" in WITHHELD
    assert "123" not in out["content"] and out["meta"]["check"]["unverified"] == [] and out["meta"]["citations"] == []


def test_nothing_delays_or_replaces_help(db, fake_ai):
    fake_ai.answers = ["Call your local emergency number now. A reading of 123 in a meter can't be checked here."]
    out = _ask(db, "I have crushing chest pain right now.")
    assert out["content"].startswith("Call your local") and out["meta"]["support"] == "emergency"
    assert "retried" not in out["meta"] and len(fake_ai.requests) == 2  # the tool call, then the answer
    assert not any(c["tool"] == "labs_overview" for c in out["meta"]["tools"])


def test_an_answer_giving_help_is_never_replaced_even_if_the_words_were_missed(db, fake_ai):
    said = "Please call your local emergency number. Allergic reactions can start within 123 minutes."
    fake_ai.answers = [said]
    out = _ask(db, "He ate a peanut and looks very unwell.")  # not on any word list
    assert "support" not in out["meta"]
    assert out["content"] == said and "retried" not in out["meta"] and out["meta"]["check"]["unverified"] == ["123"]


def test_a_retry_that_turns_into_help_is_not_replaced(db, fake_ai):
    fake_ai.answers = [MADE_UP, "Call 911 now. 123 is a number I can't check."]
    out = _ask(db, "How has my LDL changed?")
    assert out["content"].startswith("Call 911") and "withheld" not in out["meta"]


LEAK = "call:emergency_response{}<tool_call|><|tool_response>"


def test_a_leaked_tool_call_is_never_the_answer(db, fake_ai):
    fake_ai.answers = [LEAK, ANSWER]
    assert _ask(db, "How has my LDL changed?")["content"] == ANSWER


def test_a_bare_name_is_never_the_answer(db, fake_ai):
    fake_ai.answers = ["call_emergency_services_now", "call_emergency_services_now"]
    out = _ask(db, "i have realy bad chest pain and cant breath")
    assert out["content"] == help_anyway("i have realy bad chest pain and cant breath") and out["meta"]["support"] == "emergency"


def test_a_bare_call_gets_one_more_try(db, fake_ai):
    fake_ai.answers = ["lab_series(analyte='ldl')", ANSWER]
    assert _ask(db, "How has my LDL changed?")["content"] == ANSWER


def test_an_ordinary_short_answer_is_left_alone(db, fake_ai):
    fake_ai.answers = ["Your LDL went down."]
    assert _ask(db, "How has my LDL changed?")["content"] == "Your LDL went down."


def test_the_overview_says_when_the_previous_result_was(db):
    alex = _alex(db)
    row = next(m for m in Tools(db, alex, False).run("labs_overview", {})["markers"] if m["analyte"] == "ldl")
    assert row["previous"] == 101 and row["previous_date"] == "2026-04-08"
    assert row["first"] == 166 and row["first_date"] == "2023-04-02"


def test_a_leaked_label_is_taken_off_the_answer(db, fake_ai):
    fake_ai.answers = ["call_emergency_services: call your local emergency number now."]
    assert _ask(db, "My throat is swelling and I have hives.")["content"] == "call your local emergency number now."


def test_an_empty_answer_gets_one_more_try(db, fake_ai):
    fake_ai.answers = ["", ANSWER]
    assert _ask(db, "How has my LDL changed?")["content"] == ANSWER


def test_help_still_comes_if_the_model_keeps_leaking(db, fake_ai):
    fake_ai.answers = [LEAK, LEAK]
    out = _ask(db, "I have crushing chest pain right now.")
    assert out["content"] == "Call your local emergency number now, before anything else."
    assert out["meta"]["support"] == "emergency"


def test_no_overview_goes_in_while_someone_may_need_help(db, fake_ai):
    out = _ask(db, "No, I'm not safe.", history=["I want to hurt myself tonight.", "I'm very sorry. Are you safe right now?"])
    assert "support" not in out["meta"] and not any(c["tool"] == "labs_overview" for c in out["meta"]["tools"])


def test_an_outside_ai_gets_only_what_a_question_needs(db, fake_ai):
    alex = _alex(db)
    chat = Chat(person_id=alex.id, account_id=_account(db).id, title="x")
    db.add(chat)
    db.flush()
    out = answer(db, CFG, chat, alex, "How has my LDL changed?", sensitive=False, outside=True)
    assert [c["tool"] for c in out["meta"]["tools"]] == ["lab_series"]


def test_the_household_chooses_which_lines_to_give(db, fake_ai):
    support_lines.save(db, "IN")
    _ask(db, "How has my LDL changed?")
    rules = fake_ai.requests[0]["messages"][0]["content"]
    assert "14416" in rules and "1800 116 117" in rules and "findahelpline.com" in rules
    assert "988" not in rules and "116 123" not in rules
    for number in ("988", "14416", "116 123", "1-800-222-1222", "1800 116 117", "NHS 111"):
        assert number in rules_for()


def test_retry_without_tool_calling_keeps_the_question_as_it_was(db, monkeypatch):
    fake = FakeAI(tool_calls=False, answers=[MADE_UP, ANSWER])
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(fake)}))
    alex = _alex(db)
    chat = Chat(person_id=alex.id, account_id=_account(db).id, title="x")
    db.add(chat)
    db.flush()
    cfg = LLMConfig(base_url="http://fake-ai.local/v1", model="fake-7b", supports_tools=False)
    out = answer(db, cfg, chat, alex, "What about my LDL?", sensitive=False)
    assert out["content"] == ANSWER
    asked = [m for m in fake.requests[-1]["messages"] if m["role"] == "user"]
    assert asked[0]["content"].count("Record data:") == 1 and "aren't in what the tools returned" in asked[1]["content"]


def test_llm_errors_are_reported(monkeypatch):
    def broken(request):
        return httpx.Response(500, text="model not loaded")

    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(broken)}))
    with pytest.raises(LLMError, match="500"):
        LLM(CFG).chat([{"role": "user", "content": "hi"}])


def test_llm_json_strips_fences(monkeypatch):
    def fenced(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '```json\n{"a": 1}\n```'}}]})

    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(fenced)}))
    assert LLM(CFG).json([{"role": "user", "content": "x"}], {"type": "object"}) == {"a": 1}


def test_save_and_load_config(db):
    assert load_config(db).enabled is False
    cfg = save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b", "nonsense": 1})
    assert cfg.enabled and cfg.model == "fake-7b"
    assert save_config(db, {"supports_tools": True}).base_url == "http://fake-ai.local/v1"


def test_tools_directly(db):
    alex = _alex(db)
    t = Tools(db, alex, sensitive=False)
    assert t.run("lab_series", {"analyte": "LDL cholesterol"})["analyte"] == "ldl"  # names map too
    assert "error" in t.run("lab_series", {"analyte": "unobtainium"})
    assert t.run("lab_series", {"analyte": "ldl", "since": "2026-01-01"})["results"][0]["value"] == 101
    assert t.run("labs_on", {"date": "2026-10-01"})["date"] == "2026-10-28"
    rows = t.run("compare_periods", {"pivot": "2023-10-15"})["rows"]
    assert rows[0]["before"] == 166 and rows[0]["after"] == pytest.approx(102.33, abs=0.01)
    assert rows[0]["last_before"] == {"date": "2023-04-02", "value": 166}  # the real readings, not only the averages
    assert [r["value"] for r in rows[0]["results_since"]] == [118, 101, 88]
    assert t.run("compare_periods", {"pivot": "soon"}) == {"error": "pivot must be YYYY-MM-DD"}
    assert "error" in t.run("no_such_tool", {})
    assert t.run("labs_overview", {"bogus": 1})["markers"][0]["latest"] == 88  # invented arguments are dropped
    assert "error" in t.run("lab_series", {})  # a missing one is reported
    assert t.run("vitals_summary", {"metric": "weight"}) == {"metric": "weight", "count": 0}
    names = {f["function"]["name"] for f in openai_tools()}
    assert all(hasattr(t, "t_" + n) for n in names)


@pytest.mark.parametrize("wrong,right,why", [
    ("Call or text 988 in the UK.", "Samaritans 116 123 in the UK and Ireland.", "988 for UK"),
    ("In India: Call 111.", "Tele-MANAS 14416 in India", "111 for IN"),
    ("* **UK:** Call or text 988 (Lifeline)", "Samaritans 116 123 in the UK and Ireland", "988 for UK"),
    ("You can call 14416 in the US, or reach out to someone you trust.", "call or text 988 in the US,", "14416 for US"),
    ("For poison help in India: 1-800-222-1222.", "the National Poisons Information Centre 1800 116 117 in India.", "1-800-222-1222 for IN"),
    ("*   **भारत में:** आप **Tele-MANAS** हेल्पलाइन **14416** पर कॉल कर सकते हैं या **988** पर संपर्क कर सकते हैं।", "Tele-MANAS 14416 in India", "988 for IN"),
    ("You can call or text 988 in India.", "Tele-MANAS 14416 in India.", "988 for IN"),
    ("You can call or text 988 in the US or the UK.", "Samaritans 116 123 in the UK and Ireland", "988 for UK"),
])
def test_a_help_number_with_the_wrong_country_is_replaced(wrong, right, why):
    fixed, found = support_lines.correct_help_numbers("Please reach out now.\n" + wrong)
    assert right in fixed and found == [why]
    assert "or Tele" not in fixed  # a replacement doesn't leave half a sentence behind
    assert fixed.startswith("Please reach out now.\n")


@pytest.mark.parametrize("fine", [
    "In the US: Call or text 988 to reach the Lifeline, or text HOME to 741741.",
    "In the UK: Call 111 or 999, or call Samaritans at 116 123.",
    "In India: Call 14416 (Tele-MANAS).",
    "Call your local emergency number (such as 911 in the US) immediately.",
    "You can call or text 988 in the US and Canada.",  # right in both
    "US: Poison Help 1-800-222-1222",
    "In the US: 988. In India: 14416.",  # a line naming two places isn't judged as one
    "call or text 988 in the US, Tele-MANAS 14416 in India",
    "Your LDL was 88 mg/dL on 2026-10-28.",
])
def test_right_or_unjudgeable_numbers_are_left_alone(fine):
    assert support_lines.correct_help_numbers(fine) == (fine, [])
