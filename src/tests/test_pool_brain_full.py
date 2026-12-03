"""Acceptance spec for docs/POOL_BRAIN_SPEC.md (identity, capability organ, global workspace, advisor, assistant)."""
import json
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from omnipool import assistent, core  # noqa: E402


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "STATE", str(tmp_path))
    monkeypatch.setattr(core, "DB", str(tmp_path / "t.db"), raising=False)
    return core.db()


KEY = "gsk_" + "Q9vT2mXa7LpR4cWz8NbY1hKd" * 2


# --- identity -----------------------------------------------------------------------------------
def test_identity_prompt_names_the_pool_brain_and_its_job():
    from omnipool import identitaet
    for rolle in ("assistent", "berater"):
        p = identitaet.prompt(rolle)
        assert "Pool Brain" in p and "API-OMNI-BRAIN" in p
        assert "Machine God" in p and "FranKenstein" in p
    with pytest.raises(ValueError):
        identitaet.prompt("nobody")


# --- capability organ ----------------------------------------------------------------------------
class FakeHTTP:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, body))
        for suffix, ans in self.answers.items():
            if url.endswith(suffix):
                return ans
        return 404, b"{}"


def test_probe_embedding_audio_vision_tts_and_unsupported():
    from omnipool import faehigkeiten as F
    ok = FakeHTTP({
        "/embeddings": (200, json.dumps({"data": [{"embedding": [0.1, 0.2, 0.3]}]}).encode()),
        "/audio/transcriptions": (200, b'{"text": ""}'),
        "/chat/completions": (200, b'{"choices": [{"message": {"content": "a dot"}}]}'),
        "/audio/speech": (200, b"RIFF" + b"\0" * 400),
    })
    for f in ("embedding", "audio", "vision", "tts"):
        res, detail = F.probe("https://x.test/v1", KEY, "m1", f, http=ok)
        assert res is True, (f, detail)
        assert KEY not in detail
    # the audio probe sends a real WAV file in a multipart body, the vision probe a data-URL image
    audio_body = [b for m, u, h, b in ok.calls if u.endswith("/audio/transcriptions")][0]
    assert b"RIFF" in audio_body and b"WAVE" in audio_body and b'name="model"' in audio_body
    vision_body = [b for m, u, h, b in ok.calls if u.endswith("/chat/completions")][0]
    assert b"data:image/png;base64," in vision_body
    bad = FakeHTTP({"/embeddings": (200, b'{"data": [{"embedding": []}]}'), "/audio/speech": (200, b"tiny")})
    assert F.probe("https://x.test/v1", KEY, "m1", "embedding", http=bad)[0] is False
    assert F.probe("https://x.test/v1", KEY, "m1", "tts", http=bad)[0] is False
    n = len(bad.calls)
    assert F.probe("https://x.test/v1", KEY, "m1", "video", http=bad) == (False, "unsupported") and len(bad.calls) == n
    err = FakeHTTP({"/embeddings": (401, ("bad key " + KEY).encode())})
    res, detail = F.probe("https://x.test/v1", KEY, "m1", "embedding", http=err)
    assert res is False and KEY not in detail


def test_waehle_returns_only_ok_models_of_that_kind(c):
    from omnipool import faehigkeiten as F
    now = 1_800_000_000
    for p, m, f, st in (("groq", "whisper-large-v3", "audio", "ok"), ("nvidia", "nv-embed", "embedding", "ok"),
                        ("mistral", "mistral-embed", "embedding", "fehler"), ("groq", "gpt-oss-20b", "chat", "ok")):
        c.execute("INSERT INTO modell(provider, model, first_seen, faehigkeit) VALUES(?,?,?,?)", (p, m, now, f))
        c.execute("UPDATE modell SET status=? WHERE provider=? AND model=?", (st, p, m))
    c.commit()
    assert F.waehle(c, "embedding") == [("nvidia", "nv-embed")]
    assert F.waehle(c, "audio") == [("groq", "whisper-large-v3")]
    assert F.waehle(c, "vision") == []


# --- global workspace ----------------------------------------------------------------------------
def test_workspace_competition_broadcast_decay_and_handler_isolation(c):
    from omnipool import gwt
    seen = []
    gwt.abonniere("*", lambda b: seen.append(("star", b["art"])))
    gwt.abonniere("neuer_key", lambda b: seen.append(("key", b["inhalt"]["slot"])))
    gwt.abonniere("neuer_key", lambda b: 1 / 0)                     # a broken organ must not break the cycle
    gwt.melde(c, "Bremse", "storm", {"provider": "groq"}, 0.4)
    gwt.melde(c, "Scanner", "neuer_key", {"slot": "GROQ5_API_KEY"}, 0.9)
    gwt.melde(c, "Berater", "idee", {"x": 1}, 0.15)
    b = gwt.zyklus(c)
    assert b["organ"] == "Scanner" and b["art"] == "neuer_key"
    assert ("key", "GROQ5_API_KEY") in seen and ("star", "neuer_key") in seen
    b2 = gwt.zyklus(c)                                              # loser decayed 0.4 -> 0.2, still wins over 0.15 -> 0.075 (dropped)
    assert b2["organ"] == "Bremse"
    assert gwt.zyklus(c) is None
    rows = gwt.letzte(c, 10)
    assert [r["organ"] for r in rows][:2] == ["Bremse", "Scanner"]
    assert c.execute("SELECT COUNT(*) FROM gwt_broadcast").fetchone()[0] == 2


# --- advisor organ -------------------------------------------------------------------------------
def test_berater_asks_a_pool_model_validates_stores_caps_and_exports(c, tmp_path):
    from omnipool import berater
    good = [{"fuer": "machine-god", "faehigkeit": "embedding", "idee": "semantic memory", "schritt": "call /v1/embeddings"},
            {"fuer": "frankenstein", "faehigkeit": "audio", "idee": "transcribe voice notes", "schritt": "use whisper"},
            {"fuer": "user", "faehigkeit": "chat", "idee": "add a mistral key", "schritt": "tab Keys & Providers"},
            {"fuer": "nobody", "faehigkeit": "x", "idee": "y", "schritt": "z"},          # invalid target: dropped
            {"fuer": "user", "faehigkeit": "", "idee": "y", "schritt": "z"}]             # empty field: dropped
    calls = []

    def ask(body, klasse):
        calls.append((body, klasse))
        return "Here:\n" + json.dumps(good), "prov/model"
    out = berater.vorschlaege(c, ask, jetzt=1_800_000_000)
    assert len(out) == 3 and {v["fuer"] for v in out} == {"machine-god", "frankenstein", "user"}
    sysmsg = json.dumps(calls[0][0])
    assert "Pool Brain" in sysmsg and calls[0][1] == "reason"
    assert "gsk_" not in sysmsg and "nvapi-" not in sysmsg
    for _ in range(berater.BERATER_PRO_TAG + 3):
        berater.vorschlaege(c, ask, jetzt=1_800_000_100)
    assert len(calls) == berater.BERATER_PRO_TAG                   # cap per UTC day holds
    assert c.execute("SELECT COUNT(*) FROM vorschlag").fetchone()[0] == 3   # deduplicated by hash
    udb = tmp_path / "unified.db"
    sqlite3.connect(udb).close()
    berater.export_unified(c, str(udb))
    berater.export_unified(c, str(udb))
    u = sqlite3.connect(udb)
    assert u.execute("SELECT COUNT(*) FROM pool_vorschlaege").fetchone()[0] == 3
    berater.export_unified(c, str(tmp_path / "missing.db"))
    assert not (tmp_path / "missing.db").exists()


# --- assistant -----------------------------------------------------------------------------------
def test_assistant_uses_the_identity_and_knows_the_new_read_actions(c):
    from omnipool import identitaet
    s = core.settings()
    sysp = assistent.system(c, s, "en")
    assert identitaet.prompt("assistent")[:200] in sysp
    for name in ("faehigkeiten", "vorschlaege", "einrichten"):
        assert name in sysp and name in assistent.READ
    e = json.loads(assistent.lies(c, "einrichten", {}))
    assert isinstance(e.get("naechste_schritte"), list) and len(e["naechste_schritte"]) <= 3
    f = json.loads(assistent.lies(c, "faehigkeiten", {}))
    assert isinstance(f, dict)
