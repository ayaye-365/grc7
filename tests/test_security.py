import asyncio
import os

import pytest

from app import (
    classify,
    detect_entities,
    extract_text,
    initial_document_status,
    mask_detected_text,
    merge_overlapping_detections,
)
from llm_gateway import LLMBlockedError, call_nvidia


def test_structured_personal_data_is_detected():
    text = "Marie Dupont email marie.dupont@example.com +212 6 11 22 33 44"
    detections = detect_entities(text)
    types = {item["entity_type"] for item in detections}
    assert "EMAIL" in types
    assert "TELEPHONE_MAROC" in types
    assert classify(text, detections) in {"C1", "C2", "C3"}


def test_secret_is_classified_c3():
    detections = detect_entities("api_key=abcdefghijklmnop")
    assert "API_KEY" in {item["entity_type"] for item in detections}
    assert classify("api_key=abcdefghijklmnop", detections) == "C3"


def test_accented_health_data_is_classified_c2():
    text = "Le document contient des données de santé."
    assert classify(text, []) == "C2"


def test_iban_is_detected_with_surrounding_text():
    iban = "MA64011519000001205000534921"
    detections = detect_entities(f"IBAN client: {iban}; fin du champ.")
    found = [item["value"] for item in detections if item["entity_type"] == "IBAN"]
    assert found == [iban]


def test_overlapping_detections_mask_the_whole_union():
    text = "ABCD12345678XYZ"
    first_start = text.index("ABCD")
    detections = [
        {
            "entity_type": "TYPE_A",
            "category": "identite",
            "confidence": 0.98,
            "method": "regex_a",
            "start": first_start,
            "end": first_start + 8,
            "value": text[first_start:first_start + 8],
        },
        {
            "entity_type": "TYPE_B",
            "category": "finance",
            "confidence": 0.95,
            "method": "regex_b",
            "start": first_start + 4,
            "end": first_start + 12,
            "value": text[first_start + 4:first_start + 12],
        },
    ]
    merged = merge_overlapping_detections(text, detections)
    masked, _ = mask_detected_text(text, merged)
    assert len(merged) == 1
    assert merged[0]["value"] == "ABCD12345678"
    assert "ABCD12345678" not in masked
    assert "ABCD" not in masked


def test_untitled_person_is_detected_and_maskable():
    text = "Le rapport a été validé par Jean Dupont hier."
    detections = detect_entities(text)
    people = [item for item in detections if item["entity_type"] == "PERSONNE"]
    merged = merge_overlapping_detections(text, people)
    masked, _ = mask_detected_text(text, merged)
    assert any("Jean Dupont" == item["value"] for item in people)
    assert "Jean Dupont" not in masked


@pytest.mark.parametrize(
    ("text", "entity_type"),
    [
        ("Contact: test.person@example.invalid", "EMAIL"),
        ("Téléphone: +212 6 12 34 56 78", "TELEPHONE_MAROC"),
        ("RIB: 123456789012345678901234", "RIB_MAROC"),
        ("IBAN: MA64011519000001205000534921", "IBAN"),
        ("CIN: AB123456", "CIN_MAROC"),
        ("Passeport: MA1234567", "PASSEPORT"),
        ("Date de naissance: 12/05/1980", "DATE_NAISSANCE"),
        ("Adresse: 12 rue des Fleurs, Rabat", "ADRESSE_POSTALE"),
        ("Plaque d'immatriculation: 12345-A-7", "PLAQUE_MAROC"),
        ("Salaire: 12 000 MAD", "SALAIRE"),
        ("Le contrat est signé par Jean Dupont.", "PERSONNE"),
    ],
)
def test_annotated_synthetic_detection_cases(text, entity_type):
    detections = detect_entities(text)
    found_types = {
        "PERSONNE" if item["entity_type"] == "PERSONNE" else item["entity_type"]
        for item in detections
    }
    assert entity_type in found_types


def test_annotated_synthetic_detection_rate():
    cases = [
        ("Contact: test.person@example.invalid", "EMAIL"),
        ("Téléphone: +212 6 12 34 56 78", "TELEPHONE_MAROC"),
        ("RIB: 123456789012345678901234", "RIB_MAROC"),
        ("IBAN: MA64011519000001205000534921", "IBAN"),
        ("CIN: AB123456", "CIN_MAROC"),
        ("Passeport: MA1234567", "PASSEPORT"),
        ("Date de naissance: 12/05/1980", "DATE_NAISSANCE"),
        ("Adresse: 12 rue des Fleurs, Rabat", "ADRESSE_POSTALE"),
        ("Plaque d'immatriculation: 12345-A-7", "PLAQUE_MAROC"),
        ("Salaire: 12 000 MAD", "SALAIRE"),
        ("Le contrat est signé par Jean Dupont.", "PERSONNE"),
    ]
    hits = sum(
        entity_type in {
            item["entity_type"] for item in detect_entities(text)
        }
        for text, entity_type in cases
    )
    print(f"Synthetic detection recall: {hits}/{len(cases)} ({hits / len(cases):.1%})")
    assert hits == len(cases)


def test_llm_is_blocked_without_configuration():
    os.environ.pop("NVIDIA_API_KEY", None)
    os.environ.pop("NVIDIA_MODEL", None)
    os.environ["NVIDIA_API_ENABLED"] = "false"
    try:
        asyncio.run(call_nvidia(
            masked_text="[PERSONNE_1]",
            question="resumer",
            validated=True,
            classification="C1",
            detector=detect_entities,
        ))
        assert False, "The LLM call should be blocked"
    except LLMBlockedError:
        pass


def test_detected_data_requires_review_and_c3_is_blocked():
    assert initial_document_status("C1", 1) == "a_verifier"
    assert initial_document_status("C2", 0) == "a_verifier"
    assert initial_document_status("C3", 0) == "bloque"
    assert initial_document_status("C0", 0) == "valide"


def test_llm_blocks_sensitive_data_in_question_and_masked_text():
    os.environ["NVIDIA_API_ENABLED"] = "true"
    for masked_text, question in (
        ("[EMAIL_1]", "Envoyer à test.user@example.com"),
        ("Contact: test.user@example.com", "Resumer le document"),
    ):
        try:
            asyncio.run(call_nvidia(
                masked_text=masked_text,
                question=question,
                validated=True,
                classification="C1",
                detector=detect_entities,
            ))
            assert False, "Sensitive text should be blocked before the network call"
        except LLMBlockedError:
            pass


def test_unreadable_format_is_blocked():
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        extract_text("document.msg", b"synthetic")
    assert error.value.status_code == 422
