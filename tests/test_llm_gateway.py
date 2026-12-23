import asyncio
import json

import httpx

import llm_gateway


def test_nvidia_gateway_request_with_local_mock(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-dummy-key")
    monkeypatch.setenv("NVIDIA_API_ENABLED", "true")
    monkeypatch.setenv("NVIDIA_MODEL", "test/mock-model")
    monkeypatch.setenv("NVIDIA_BASE_URL", "https://nvidia.invalid/v1")

    captured = []

    def mock_provider(request):
        captured.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Réponse synthétique"}}]},
        )

    actual_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(mock_provider)
    monkeypatch.setattr(
        llm_gateway.httpx,
        "AsyncClient",
        lambda **kwargs: actual_async_client(transport=transport, **kwargs),
    )

    response = asyncio.run(
        llm_gateway.call_nvidia(
            masked_text="Rapport: [PERSONNE_1]",
            question="Résume le document",
            validated=True,
            classification="C1",
            detector=lambda _: [],
        )
    )

    assert response.text == "Réponse synthétique"
    assert response.model == "test/mock-model"
    assert len(captured) == 1
    request = captured[0]
    assert request.url == "https://nvidia.invalid/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-only-dummy-key"
    payload = json.loads(request.content)
    assert payload["model"] == "test/mock-model"
    assert payload["messages"][1]["content"] == (
        "Rapport: [PERSONNE_1]\n\nQuestion: Résume le document"
    )
