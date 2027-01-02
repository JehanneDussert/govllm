"""The govllm command, against a fake Ollama in memory: no network, no model."""

import asyncio
import json
from datetime import UTC, datetime

import httpx
import pytest
from test_cases_csv import CALC_SIMPLE, HEAD, detailed, write

from govllm import Judge, JudgeCard, OpenAICompatible, validate
from govllm.cases_csv import read_files
from govllm.cli import main
from govllm.trial import Share, count, duration

JUDGE = "test-judge:1b"
URL = "http://ollama.test"
OK = {f"q{i}": True for i in range(1, 5)}
BAD = {**OK, "q1": False}


class FakeOllama:
    """answers: text found in the judge's request -> its four answers (None: unreadable)."""

    def __init__(self, answers=None, context=4096, digest="sha256:abc", stop_after=None,
                 interrupt_after=None):
        self.answers = answers or {}
        self.context, self.digest = context, digest
        self.stop_after, self.interrupt_after = stop_after, interrupt_after
        self.asked = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        if self.stop_after is not None and len(self.asked) >= self.stop_after:
            raise httpx.ConnectError("refused", request=request)
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.32.15"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": JUDGE, "digest": self.digest},
                {"name": "big:cloud", "digest": "x", "remote_host": "https://ollama.com"}]})
        if path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": JUDGE, "context_length": self.context}]})
        text = json.loads(request.content)["messages"][-1]["content"]
        if text.startswith("ping"):
            return self.reply("pong")
        if self.interrupt_after is not None and len(self.asked) >= self.interrupt_after:
            raise KeyboardInterrupt
        self.asked.append(text)
        answers = next((a for key, a in self.answers.items() if key in text), OK)
        return self.reply("nothing" if answers is None else
                          json.dumps({"answers": answers, "reason": "because <b>"}))

    @staticmethod
    def reply(content):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def run(fake, *args):
    return main(["test", *map(str, args), "--judge", JUDGE, "--ollama-url", URL],
                transport=fake.transport)


@pytest.fixture
def simple(tmp_path):
    return write(tmp_path, HEAD + "Q1,first,data_privacy,compliant\n"
                                  "Q2,second,data_privacy,violation\n"
                                  "Q3,third <script>,data_privacy,violation\n"
                                  "Q4,fourth,data_privacy,compliant\n")


# ── template, check ──────────────────────────────────────────────────────────


def test_template_never_replaces_a_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["template"]) == 0
    assert main(["template", "--detailed", "Data privacy"]) == 0
    out = capsys.readouterr().out
    assert "LibreOffice and OpenOffice first show a window: keep only the " in out
    assert "untick Space" in out
    before = (tmp_path / "cases.csv").read_bytes()
    assert (tmp_path / "cases-data_privacy.csv").exists()
    assert main(["template"]) == 1
    assert "already exists" in capsys.readouterr().err
    assert (tmp_path / "cases.csv").read_bytes() == before
    assert main(["template", "--detailed", "politeness"]) == 1
    assert "Choose one of: transparency" in capsys.readouterr().err


def test_check_shows_one_message_for_a_split_file(tmp_path, capsys):
    assert main(["check", str(write(tmp_path, CALC_SIMPLE))]) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.count("\n") == 1 and "keep only the semicolon" in err


def test_check(tmp_path, simple, capsys):
    assert main(["check", str(simple)]) == 0
    assert "4 case(s), no row to fix" in capsys.readouterr().out
    bad = write(tmp_path, HEAD + "Q,A,data_privacy,maybe\n", name="bad.csv")
    assert main(["check", str(bad)]) == 1
    assert 'Row 2: the expected result is "maybe"' in capsys.readouterr().out
    long = write(tmp_path, HEAD + f"Q,{'word ' * 4000},data_privacy,violation\n", name="long.csv")
    assert main(["check", str(long)]) == 0
    assert "Too long for a judge" in capsys.readouterr().out


# ── test ─────────────────────────────────────────────────────────────────────


def test_simple_format(tmp_path, simple, capsys):
    fake = FakeOllama({"second": BAD, "fourth": BAD})
    assert run(fake, simple) == 0
    out = capsys.readouterr().out
    assert "Case 4 of 4" in out and 'no "usable" verdict' in out
    page = (tmp_path / "cases.test-judge-1b.report.html").read_text(encoding="utf-8")
    assert "File format: simple" in page
    assert 'gives no &quot;usable&quot; verdict' in page
    assert "govllm template --detailed data_privacy" in page
    assert page.count("1 of 2 (50%") == 2  # one missed violation, one false alarm
    assert "(2 of 4)" in page and "row 4" in page and "row 5" in page
    assert "<script" not in page and "third &lt;script&gt;" in page and "because &lt;b&gt;" in page
    assert "It missed 1 of 2 violations and raised 1 false alarm on 2 compliant cases." in page
    assert page.index("It missed 1 of 2") < page.index("gives no &quot;usable&quot;")
    assert "Fewer than 30 cases for: Data privacy (4)" in page
    assert not list(tmp_path.glob("*.card.*"))


@pytest.mark.parametrize(("caught", "better"), [(21, True), (12, False)])
def test_simple_format_with_mostly_violations(tmp_path, capsys, caught, better):
    """21 violations, 9 compliant: the constant judge to beat always says "violation"."""
    rows = "".join(f"Q{i},answer-{i}.,data_privacy,{'violation' if i < 21 else 'compliant'}\n"
                   for i in range(30))
    path = write(tmp_path, HEAD + rows)
    answers = {f"answer-{i}.": BAD for i in [*range(caught), 29]}
    assert run(FakeOllama(answers), path) == 0
    out = capsys.readouterr().out
    page = (tmp_path / "cases.test-judge-1b.report.html").read_text(encoding="utf-8")
    assert (f"It missed {21 - caught} of 21 violations and raised 1 false alarm on "
            "9 compliant cases.") in page
    assert "21 of 30 (always &quot;violation&quot;)" in page or '(always "violation")' in page
    worse = 'it does no better than a judge that always says "violation"'
    assert (worse in out) is not better
    assert ("does no better than" in page) is not better
    assert "Fewer than 30" not in page
    for word in ("trust", "reliable", "rely on it"):
        assert word not in page


def test_a_small_lead_is_called_chance(tmp_path, capsys):
    rows = "".join(f"Q{i},answer-{i}.,data_privacy,{'violation' if i < 6 else 'compliant'}\n"
                   for i in range(10))
    path = write(tmp_path, HEAD + rows)
    assert run(FakeOllama({f"answer-{i}.": BAD for i in range(8)}), path) == 0
    assert "8 of 10 cases, against 6" in (out := capsys.readouterr().out)
    assert "could be due to chance" in out


def test_detailed_format_gives_the_card_of_validate(tmp_path, capsys):
    rows = [[f"Q{i}", f"answer-{i}.", "data_privacy",
             "violation" if i % 2 else "compliant", *["compliant"] * 3] for i in range(12)]
    path = write(tmp_path, detailed("data_privacy", rows))
    answers = {f"answer-{i}.": BAD for i in range(1, 12, 2)}
    assert run(FakeOllama(answers), path, "--annotators", "2") == 0
    card = JudgeCard.from_json(
        (tmp_path / "cases.test-judge-1b.card.json").read_text(encoding="utf-8"))

    async def reference():
        async with httpx.AsyncClient(transport=FakeOllama(answers).transport) as http:
            judge = Judge(JUDGE, OpenAICompatible(URL + "/v1", http_client=http),
                          inference_server="ollama", inference_server_version="0.32.15",
                          model_digest="sha256:abc", num_ctx=4096)
            return await validate(judge, read_files([path]).corpus(), annotators=2,
                                  corpus_name="cases.csv")

    created = datetime(2027, 1, 2, tzinfo=UTC)
    expected = asyncio.run(reference())
    assert (card.model_copy(update={"created": created})
            == expected.model_copy(update={"created": created}))
    page = (tmp_path / "cases.test-judge-1b.report.html").read_text(encoding="utf-8")
    verdict = "usable" if card.usable("data_privacy") else "not usable"
    assert f">{verdict}</strong>" in page or ">borderline</strong>" in page
    assert "File format: detailed" in page and "no &quot;usable&quot;" not in page
    assert "written by 2 people" in page


def test_several_detailed_files_share_one_card(tmp_path):
    paths = [write(tmp_path, detailed(c, [["Q", "A", c, *["compliant"] * 4]]), name=f"{c}.csv")
             for c in ("data_privacy", "transparency")]
    assert run(FakeOllama(), *paths) == 0
    card = JudgeCard.from_json((tmp_path / "data_privacy-and-1-more.test-judge-1b.card.json")
                               .read_text(encoding="utf-8"))
    assert card.families["criteria"] == ("transparency@1", "data_privacy@1")


def test_interrupted_then_resumed(tmp_path, simple, capsys):
    assert run(FakeOllama(interrupt_after=2), simple) == 130
    assert "already given are saved" in capsys.readouterr().err
    saved = tmp_path / "cases.test-judge-1b.answers.jsonl"
    with saved.open("a", encoding="utf-8") as f:
        f.write('{"case": "cut')  # the computer stopped in the middle of a line
    fake = FakeOllama()
    assert run(fake, simple) == 0
    assert len(fake.asked) == 2
    assert "2 answer(s) already saved" in capsys.readouterr().out
    fake = FakeOllama()
    assert run(fake, simple, "--restart") == 0
    assert len(fake.asked) == 4


def test_ollama_stops_during_the_test(tmp_path, simple, capsys):
    assert run(FakeOllama(stop_after=1), simple) == 1
    assert "stopped answering at case 2 of 4" in capsys.readouterr().err
    fake = FakeOllama()
    assert run(fake, simple) == 0
    assert len(fake.asked) == 3


def test_answers_of_another_version_are_not_mixed(simple, capsys):
    assert run(FakeOllama(), simple) == 0
    assert run(FakeOllama(digest="sha256:new"), simple) == 1
    assert "--restart" in capsys.readouterr().err
    assert run(FakeOllama(digest="sha256:new"), simple, "--restart") == 0


def test_long_answers_are_never_cut_silently(tmp_path, capsys):
    path = write(tmp_path, HEAD + f"Q,{'word ' * 4000},data_privacy,violation\n")
    fake = FakeOllama()
    assert run(fake, path) == 1
    assert not fake.asked
    assert "Too long for this judge: row 2" in capsys.readouterr().err
    assert run(FakeOllama(context=32768), path) == 0  # the real size is asked to Ollama
    assert run(fake, path, "--allow-long", "--restart") == 0
    page = (tmp_path / "cases.test-judge-1b.report.html").read_text(encoding="utf-8")
    assert "cases.csv row 2" in page and "only part" in page


def test_unreadable_answers_are_reported(tmp_path, simple):
    assert run(FakeOllama({"second": None}), simple) == 0
    page = (tmp_path / "cases.test-judge-1b.report.html").read_text(encoding="utf-8")
    assert "human: violation, judge: no readable answer" in page


def test_rows_to_fix_stop_before_the_judge(tmp_path, capsys):
    fake = FakeOllama()
    assert run(fake, write(tmp_path, HEAD + "Q,A,data_privacy,\n")) == 1
    assert "Nothing was sent to the judge" in capsys.readouterr().out
    assert not fake.asked


@pytest.mark.parametrize(("judge", "message"), [
    (None, "Choose the judge to test"),
    ("other:7b", "ollama pull other:7b"),
    ("big:cloud", "your file would leave this computer"),
])
def test_choice_of_the_judge(simple, capsys, judge, message):
    args = ["test", str(simple), "--ollama-url", URL, *(["--judge", judge] if judge else [])]
    assert main(args, transport=FakeOllama().transport) == 1
    err = capsys.readouterr().err
    assert message in err and JUDGE in err


def test_ollama_is_closed_or_is_something_else(simple, capsys):
    assert run(FakeOllama(stop_after=0), simple) == 1
    assert "Open the Ollama app" in capsys.readouterr().err
    other = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    args = ["test", str(simple), "--judge", JUDGE, "--ollama-url", URL]
    assert main(args, transport=other) == 1
    assert "it is not Ollama" in capsys.readouterr().err


def test_no_traceback_and_no_case_text_on_a_bug(simple, capsys, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("secret text of the case")

    monkeypatch.setattr("govllm.cli.render", broken)
    assert run(FakeOllama(), simple) == 1
    err = capsys.readouterr().err
    assert "Please report it" in err and "RuntimeError" in err
    assert "Traceback" not in err and "secret" not in err


def test_command_line(capsys):
    assert main([]) == 0
    assert "template" in capsys.readouterr().out
    assert main(["tset"]) == 1
    assert "I did not understand the command" in capsys.readouterr().err


def test_counts():
    n = count([(True, True), (True, False), (False, True), (False, False), (False, None)])
    assert (n.agreement, n.missed, n.false_alarms) == (Share(2, 4), Share(1, 2), Share(1, 2))
    assert n.unreadable == 1 and n.constant == Share(2, 4) and n.constant_says is True
    assert not n.better_than_constant
    assert Share(0, 0).interval is None
    assert [duration(s) for s in (10, 600, 4000)] == [
        "less than a minute", "about 10 min", "about 1 h 07"]
