import json

import pytest

from stock_research import config, llm, storage


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def fake_chat(reply):
    calls = []
    def chat(model, system, user, schema):
        calls.append(user)
        return json.dumps(reply)
    chat.calls = calls
    return chat


def test_chunking_respects_size_and_keeps_text():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(20))
    chunks = storage.chunk_text(text, size=600)
    assert len(chunks) > 3 and all(len(c) <= 900 for c in chunks)
    assert "Paragraph 0" in chunks[0] and "Paragraph 19" in chunks[-1]


def test_add_document_dedupes():
    assert storage.add_document("TCS", "news", "T", "2026-12-01", "http://x", "s", "body")
    assert not storage.add_document("TCS", "news", "T", "2026-12-01", "http://x", "s", "body")


def test_retrieval_returns_closest_with_source_and_age():
    storage.add_document("NXST", "news", "Nexus occupancy 97%", "2026-11-03", "u1", "Deck", "occupancy 97% leased")
    storage.add_document("NXST", "news", "Cricket result", "2026-11-04", "u2", "News", "cricket match score")
    def fake_embed(model, texts):
        return [[1.0, 0.0] if ("occupancy" in t or "leased" in t) else [0.0, 1.0] for t in texts]
    assert llm.embed_pending(embed=fake_embed) == 2
    top = llm.search("what is the occupancy", symbol="NXST", k=1, embed=fake_embed)[0]
    assert top["title"] == "Nexus occupancy 97%" and top["source"] == "Deck" and top["age_days"] is not None


def test_keyword_bonus_beats_pure_embedding_when_terms_match():
    storage.add_document("NXST", "news", "A", "2026-11-03", "u1", "s", "glossary of terms and definitions")
    storage.add_document("NXST", "news", "B", "2026-11-03", "u2", "s", "trading occupancy 94% leasing occupancy 97%")
    same = lambda model, texts: [[1.0, 0.0] for _ in texts]          # embeddings tie: only keywords differ
    llm.embed_pending(embed=same)
    assert llm.search("leasing occupancy and trading occupancy", "NXST", k=1, embed=same)[0]["title"] == "B"


# ---------------------------------------------------------------- two-model comparison and consensus tagging
def seed_headlines(titles):
    for i, t in enumerate(titles):
        storage.add_document("TCS", "news", t, "2026-12-01", f"http://x/{i}", "s", t)


def model_chat(answers):
    """answers: {model: {title_substring: label}}; records the order in which models are called."""
    calls = []
    def chat(model, system, user, schema):
        calls.append(model)
        for key, label in answers[model].items():
            if key in user:
                return json.dumps({"label": label, "reason": "r"})
        return json.dumps({"label": "neutral", "reason": "r"})
    chat.calls = calls
    return chat




def test_new_passages_are_saved_in_one_go_and_the_store_is_compacted(monkeypatch):
    from contextlib import closing
    calls = {"add": 0, "optimize": 0}
    class Table:
        def add(self, data): calls["add"] += 1
        def stats(self): return {"fragment_stats": {"num_fragments": 25}}
        def optimize(self): calls["optimize"] += 1
    monkeypatch.setattr(llm, "_vector_db", lambda: None)
    monkeypatch.setattr(llm, "_vector_table", lambda db=None: Table())
    monkeypatch.setattr(llm, "_indexed_ids", lambda t: set())
    rows = [(f"c{i}", "text", "d", "S", "bond_doc", "t", "s", "2026-12-24", "u") for i in range(70)]
    class Conn:
        def execute(self, *a): return type("R", (), {"fetchall": lambda self: rows})()
        def close(self): pass
    monkeypatch.setattr(llm.storage, "connect", lambda: Conn())
    assert llm.embed_pending(embed=lambda m, texts: [[0.1, 0.2]] * len(texts)) == 70
    assert calls == {"add": 1, "optimize": 1}                       # 70 passages, 3 embedding batches, 1 save, then compacted
