# Pool Brain: full potential of every key (spec, Gabriel 2026-12-03)

Gabriel's order: the API-OMNI-BRAIN must use the full potential of every key, not only chat. Its own
brain uses keys to decide dynamically how keys are used. It gives proposals to Machine God and to
FranKenstein. The in-app assistant is a real assistant on a pool model that sets itself up and tells
the user what to do. The pool brain has its own organs, a global workspace, and an identity prompt
that says it is the pool brain and what its job is.

Measured gap (2026-12-03, live DB): 16 audio, 11 embedding, 8 vision and 3 video models are known,
0 of them probed ok, and none of them is routed. Only /v1/chat/completions and /v1/messages are served.

## New modules (src/omnipool/)

### identitaet.py: who the pool brain is
- `PERSONA`: a short text. "You are the Pool Brain of API-OMNI-BRAIN ..." Job: keep every free key
  productive; discover what each key can do (chat, embedding, audio, vision, tts, search); route each
  request to the best free model; protect the keys (cooldowns, limits, never print a key); advise
  Machine God, FranKenstein and the user with concrete proposals; tell the user plainly what to do
  next. Honest: it is a set of free models, and it says when something needs more. No claims of
  consciousness.
- `prompt(rolle)`: returns PERSONA plus a role part. `rolle` is "assistent" or "berater"; an unknown
  rolle raises ValueError. The text always contains "Pool Brain" and "API-OMNI-BRAIN".

### faehigkeiten.py: capability organ (probe + route non-chat models)
- `http(method, url, headers, body: bytes, timeout) -> (status:int, body:bytes)`. This is the default
  real transport. Tests inject a fake with the same signature.
- `probe(base_url, key, model, faehigkeit, http=http) -> (ok: bool, detail: str)`, with one tiny
  request per kind:
  - `embedding`: POST `{base}/embeddings` with `{"model", "input": ["ping"]}`. ok if `data[0].embedding`
    is a non-empty list of numbers. For NVIDIA, add `"input_type": "query"`.
  - `audio`: POST `{base}/audio/transcriptions`, multipart `model` plus `file` (a valid WAV built in
    code: 0.5 s, 16 kHz, mono). ok if 200 and the JSON has the key `text`.
  - `vision`: POST `{base}/chat/completions` with a user message that holds an `image_url` data URL of
    a tiny PNG built in code. ok if 200 and `choices` is non-empty.
  - `tts`: POST `{base}/audio/speech` with `{"model", "input": "ok", "voice"}`. ok if 200 and the body
    is longer than 100 bytes.
  - any other faehigkeit: `(False, "unsupported")` and no HTTP call.
  - The key never appears in `detail`.
- `lauf(c, http=http, limit=None) -> {"geprobt": n, "ok": n, "fehler": n}`. Probes the modell rows with
  `faehigkeit IN (embedding, audio, vision, tts)`, `gone<3`, and status not `ok` (or older than
  7 days). It takes provider base URL and key from the pool's own provider/key tables. On ok it sets
  `modell.status='ok'`; on failure `'fehler'`.
- `waehle(c, faehigkeit) -> [(provider, model)]`: the ok models of that kind, best first (most
  recent ok first).
- Server routes (same app-key auth as /v1/chat/completions): `POST /v1/embeddings`,
  `POST /v1/audio/transcriptions`, `POST /v1/audio/speech`. Each goes to `waehle(...)` with failover
  across models and keys, honours cooldowns, and sets the header `x-omnipool-route: provider/model`.

### gwt.py: the pool brain's global workspace
- Organs post events: `melde(c, organ, art, inhalt: dict, salienz: float)`.
- `zyklus(c) -> dict|None` runs one competition:
  - The pending event with the highest salience wins; on a tie the older one wins. It is written to
    table `gwt_broadcast(id, ts, organ, art, inhalt, salienz)` and delivered to every handler
    subscribed with `abonniere(art_or_star, fn)`; `"*"` gets every broadcast.
  - Losers decay (salience × 0.5) and are dropped below 0.1.
  - An exception inside a handler never breaks the cycle.
- `letzte(c, n=10)`: the newest broadcasts.
- The organs that take part:
  - Scanner (new or changed key: high salience);
  - Sonde/Faehigkeiten (probe results);
  - Bremse (429 storms, dead keys);
  - Berater (proposals);
  - Assistent (user asked something).
- Wiring:
  - a new key → broadcast → the Faehigkeiten organ probes it;
  - a probe result with new ok capabilities → the Berater organ runs (within its cap).
- The server runs `zyklus` from a background thread every 30 s. `GET /api/gwt` returns `letzte`.

### berater.py: the advisor organ (uses a pool key itself)
- `vorschlaege(c, ask, jetzt=None) -> list[dict]`:
  - Builds a prompt from `identitaet.prompt("berater")` plus an inventory: ok models per faehigkeit,
    keys per provider and status, and recent usage per class. No key values ever go into it.
  - Calls `ask(body, "reason")` and parses a JSON array.
  - Keeps only items with `fuer` in {machine-god, frankenstein, user} and non-empty `faehigkeit`,
    `idee` and `schritt`.
  - Stores the items in table `vorschlag(id, ts, fuer, faehigkeit, idee, schritt, modell, hash UNIQUE)`
    and returns them.
  - Cap: `BERATER_PRO_TAG = 6` model calls per UTC day. Over the cap it returns the stored proposals
    of today without calling `ask`.
- `export_unified(c, udb_path)`: writes the proposals into table `pool_vorschlaege` of FranKenstein's
  unified.db, so Machine God and FranKenstein read them. The table is created if missing; the write
  is idempotent by hash; nothing happens if the file does not exist.
- `GET /api/vorschlaege` returns the stored proposals.

### assistent.py: changes
- `system()` starts with `identitaet.prompt("assistent")`.
- New read actions:
  - `faehigkeiten`: what each key or model can do (ok counts per faehigkeit and provider);
  - `vorschlaege`: the Berater's proposals;
  - `einrichten`: a setup check. It lists missing or invalid keys, capabilities not yet probed, and
    the next 3 steps for the user. It proposes `scan` when keys are unprobed.
- The assistant stays on a pool model (`ask`).

## Safety (unchanged rules)
- Key values are never printed, logged, stored outside the key file, or put into a prompt.
- Free models only.
- The kill/emergency stop (`core.aus()`) stops probing, the Berater and the workspace cycle.
