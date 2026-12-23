"""`groundtruth.py seed` must refuse before any write (corpus encoding, existing results)."""

import asyncio
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import groundtruth  # noqa: E402
import mojibake  # noqa: E402

SOUND = "Déjà vu — « Œuvre » à 5 €, l’ÉTÉ…  → ok 🙂"


def damage(s: str) -> str:
    return "".join(mojibake._cp1252(b) for b in s.encode("utf-8"))


def test_sound_text_is_accepted():
    for s in (SOUND, "QUALITÉ\u00a0»", "«\u00a0À\u00a0»", "Â", "Ã", "São Paulo", "âge, â la", "naïve"):
        assert mojibake.find_damaged(s) == [], s


@pytest.mark.parametrize("char", list("éèàçêîôûÉÀœŒ«»—–’“”…€→≥🙂\u00a0\ufeff"))
def test_every_damaged_character_is_found(char):
    assert mojibake.find_damaged(f"a{damage(char)}b")


def test_path_of_the_damaged_field():
    data = {"cases": [{"source": SOUND}, {"source": damage("données")}]}
    assert list(mojibake.damaged_fields(data)) == [".cases[1].source"]


class FakeConn:
    def __init__(self, results, table=True):
        self.results, self.table, self.sql = results, table, []

    async def execute(self, sql):
        self.sql.append(sql)

    async def fetchval(self, sql):
        return self.results if "count(*)" in sql else ("t" if self.table else None)

    def transaction(self):
        class T:
            async def __aenter__(self): ...
            async def __aexit__(self, *a): ...
        return T()

    async def close(self): ...

    @property
    def dropped(self):
        return any("DROP TABLE" in s for s in self.sql)


@pytest.fixture
def seed(monkeypatch, tmp_path):
    def run(conn, *flags, text=SOUND):
        corpus = tmp_path / "corpus.json"
        corpus.write_text(json.dumps({"cases": [{"criterion": "c", "prompt": text, "response": "r",
                                                 "expected": {"q1": True}}]}), encoding="utf-8")
        posted = []

        class Client:
            def __init__(self, **k): ...
            async def __aenter__(self): return self
            async def __aexit__(self, *a): ...

            async def post(self, url, json):
                posted.append(json)
                return types.SimpleNamespace(raise_for_status=lambda: None,
                                             json=lambda: {**json, "id": "x"})

        async def connect(url):
            return conn

        monkeypatch.setattr(groundtruth, "CORPUS_PATH", corpus)
        monkeypatch.setattr(groundtruth.httpx, "AsyncClient", Client)
        monkeypatch.setitem(sys.modules, "asyncpg", types.SimpleNamespace(connect=connect))
        asyncio.run(groundtruth.cmd_seed(groundtruth.build_parser().parse_args(["seed", *flags])))
        return posted
    return run


def test_refuses_existing_results(seed):
    conn = FakeConn(4707)
    with pytest.raises(SystemExit, match="4707 result"):
        seed(conn)
    assert not conn.dropped


def test_refuses_damaged_corpus_before_connecting(seed):
    conn = FakeConn(0)
    with pytest.raises(SystemExit, match="badly decoded"):
        seed(conn, "--erase-results", text=damage(SOUND))
    assert conn.sql == []


def test_one_flag_does_not_open_the_other_lock(seed):
    conn = FakeConn(3)
    with pytest.raises(SystemExit, match="3 result"):
        seed(conn, "--allow-damaged-text", text=damage(SOUND))
    assert not conn.dropped


@pytest.mark.parametrize("conn,flags", [(FakeConn(0), []), (FakeConn(0, table=False), []),
                                        (FakeConn(5), ["--erase-results"])])
def test_seeds(seed, conn, flags):
    assert [c["prompt"] for c in seed(conn, *flags)] == [SOUND]
    assert conn.dropped
