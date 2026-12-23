import json

import pytest

import app
from generate_dataset import (
    load_corrections,
    make_synthetic_documents,
    parse_public_corpus,
    split_by_template,
)
from ner_data import ENTITY_TYPES, labeled_document


def test_synthetic_dataset_has_exact_offsets_bio_tags_and_grouped_splits():
    documents = make_synthetic_documents(100, seed=31)
    assert len(documents) == 100
    assert {entity["label"] for item in documents for entity in item["entities"]} == set(
        ENTITY_TYPES
    )
    for document in documents:
        assert len(document["tokens"]) == len(document["ner_tags"])
        for entity in document["entities"]:
            assert document["text"][entity["start"]:entity["end"]] == entity["text"]
            if entity["label"] == "PERSONNE":
                assert "Test" in entity["text"]
            elif entity["label"] == "EMAIL":
                assert entity["text"].endswith("@example.invalid")
            elif entity["label"] == "CIN":
                assert entity["text"].startswith("ZZ")
            elif entity["label"] == "ICE":
                assert entity["text"].startswith("000")
            elif entity["label"] == "RIB":
                assert len(entity["text"]) == 24 and entity["text"].startswith("000000")
            elif entity["label"] == "IBAN":
                assert entity["text"].startswith("MA00")

    splits = split_by_template(documents, seed=31)
    template_ids = {
        name: {item["template_id"] for item in records}
        for name, records in splits.items()
    }
    assert not template_ids["train"] & template_ids["validation"]
    assert not template_ids["train"] & template_ids["test"]
    assert not template_ids["validation"] & template_ids["test"]
    assert sum(map(len, splits.values())) == 100


def test_offsets_are_half_open_and_bio_labels_cover_entity_tokens():
    text = "La personne Lina Test0001 est connue."
    start = text.index("Lina")
    end = text.index(" est")
    document = labeled_document(
        text,
        [{"start": start, "end": end, "label": "PERSONNE"}],
        document_id="test-1",
        template_id="template-1",
        language="fr",
    )
    assert document["entities"][0]["text"] == "Lina Test0001"
    assert document["ner_tags"] == ["O", "O", "B-PERSONNE", "I-PERSONNE", "O", "O"]


def test_public_wikiner_import_requires_provenance_and_maps_person(tmp_path):
    corpus = tmp_path / "sample.txt"
    corpus.write_text(
        "Nadia|PROPN|B-PER travaille|VERB|O Rabat|PROPN|B-LOC\n",
        encoding="utf-8",
    )
    documents = parse_public_corpus(corpus, "CC BY 4.0", "WikiNER, version de test")
    assert len(documents) == 1
    item = documents[0]
    assert item["source"] == "public"
    assert item["source_license"] == "CC BY 4.0"
    assert item["entities"] == [{"start": 0, "end": 5, "label": "PERSONNE", "text": "Nadia"}]
    assert item["ner_tags"] == ["B-PERSONNE", "O", "O"]

    with pytest.raises(ValueError, match="licence"):
        parse_public_corpus(corpus, "", "attribution")


def test_fixed_regex_detection_wins_over_overlapping_local_ner(monkeypatch):
    text = "RIB 000000000000000000000600."
    start = text.index("000")
    end = start + 24
    monkeypatch.setattr(
        app,
        "_load_trained_ner",
        lambda: lambda _: [{
            "entity_group": "RIB",
            "start": start,
            "end": end,
            "score": 0.99,
        }],
    )
    detections = app.detect_entities(text)
    rib_detections = [item for item in detections if item["entity_type"] == "RIB_MAROC"]
    assert len(rib_detections) == 1
    assert rib_detections[0]["method"] == "regex"


def test_email_and_api_key_patterns_do_not_capture_sentence_periods():
    text = "Contact test@example.invalid. Clé api_key=TEST_000000000001_NOT_A_SECRET."
    detections = app.detect_entities(text)
    values_by_type = {
        entity_type: [item["value"] for item in detections if item["entity_type"] == entity_type]
        for entity_type in ("EMAIL", "API_KEY")
    }
    assert values_by_type["EMAIL"] == ["test@example.invalid"]
    assert values_by_type["API_KEY"] == ["api_key=TEST_000000000001_NOT_A_SECRET"]


def test_synthetic_review_correction_is_saved_as_training_jsonl(monkeypatch, tmp_path):
    text = "Phrase fictive avec Lina Test0001."
    start = text.index("Lina")
    end = text.index(".")
    corrections = tmp_path / "corrections.jsonl"
    monkeypatch.setenv("GRC7_NER_CORRECTIONS_ENABLED", "true")
    monkeypatch.setenv("GRC7_NER_CORRECTIONS_PATH", str(corrections))
    monkeypatch.setattr(app, "audit", lambda *args: None)

    result = app.record_ner_correction(
        text,
        start,
        end,
        "PERSONNE",
        True,
        "test",
    )
    record = json.loads(corrections.read_text(encoding="utf-8").strip())
    assert result == {"status": "saved", "entity_type": "PERSONNE"}
    assert record["source"] == "human_correction"
    assert record["entities"][0]["text"] == "Lina Test0001"
    assert record["text"][record["entities"][0]["start"]:record["entities"][0]["end"]] == "Lina Test0001"
    assert load_corrections(corrections)[0]["ner_tags"] == record["ner_tags"]


def test_corrections_are_disabled_by_default(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.delenv("GRC7_NER_CORRECTIONS_ENABLED", raising=False)
    with pytest.raises(HTTPException) as error:
        app.record_ner_correction("Lina Test0001", 0, 4, "PERSONNE", True, "test")
    assert error.value.status_code == 403


def test_correction_requires_synthetic_confirmation(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setenv("GRC7_NER_CORRECTIONS_ENABLED", "true")
    with pytest.raises(HTTPException) as error:
        app.record_ner_correction("Lina Test0001", 0, 4, "PERSONNE", False, "test")
    assert error.value.status_code == 422


def test_smoke_model_is_declared_available_by_default(monkeypatch):
    monkeypatch.delenv("GRC7_NER_MODEL_DIR", raising=False)
    status = app.config_status()
    assert status["ner"]["model_configured"] is True
