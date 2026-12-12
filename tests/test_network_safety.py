import httpx
import pytest


@pytest.mark.allow_blocked_provider_attempt
def test_network_guard_blocks_groq_and_gemini_hosts():
    with httpx.Client() as client:
        with pytest.raises(RuntimeError, match="mock the provider client"):
            client.get("https://api.groq.com/openai/v1/models")
        with pytest.raises(RuntimeError, match="mock the provider client"):
            client.get("https://generativelanguage.googleapis.com/v1/models")
