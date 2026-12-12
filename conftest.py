import socket

import httpx
import pytest


_PROVIDER_HOSTS = {
    "api.groq.com",
    "generativelanguage.googleapis.com",
    "aiplatform.googleapis.com",
}


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "allow_blocked_provider_attempt: expected attempt used to verify the network guard",
    )


def _is_provider_host(host: str | None) -> bool:
    if not host:
        return False
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in _PROVIDER_HOSTS)


@pytest.fixture(autouse=True)
def block_external_llm_provider_calls(monkeypatch, request):
    """Keep test runs offline for Groq and Gemini even when developer keys exist."""
    from app.config.settings import settings

    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    attempted_hosts: list[str] = []

    def blocked(host: str | None):
        if _is_provider_host(host):
            attempted_hosts.append(host or "<unknown>")
            raise RuntimeError(
                f"Test attempted outbound LLM provider network access to {host}; "
                "mock the provider client instead."
            )

    original_connect = socket.socket.connect

    def guarded_connect(sock, address):
        host = address[0] if isinstance(address, tuple) and address else None
        blocked(host)
        return original_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    original_httpx_send = httpx.Client.send

    def guarded_httpx_send(client, request_obj, *args, **kwargs):
        blocked(request_obj.url.host)
        return original_httpx_send(client, request_obj, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "send", guarded_httpx_send)
    original_async_send = httpx.AsyncClient.send

    async def guarded_async_send(client, request_obj, *args, **kwargs):
        blocked(request_obj.url.host)
        return await original_async_send(client, request_obj, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", guarded_async_send)
    yield
    if attempted_hosts and "allow_blocked_provider_attempt" not in request.node.keywords:
        pytest.fail(
            "Blocked outbound LLM provider request(s): "
            + ", ".join(attempted_hosts)
        )
