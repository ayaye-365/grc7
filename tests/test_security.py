import asyncio
import os

from app import classify, detect_entities, extract_text, initial_document_status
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
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        extract_text("document.msg", b"synthetic")
    assert error.value.status_code == 422
