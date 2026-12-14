"""Functional tests runnable without Qt, credentials, network, or hardware."""
from pathlib import Path
import pytest
from spm_studio.ai.security import checked_child,redact
from spm_studio.assistant.agents.providers import endpoint,request_chat
from spm_studio.core.registry import discover_modules


def test_standalone_shared_code_and_module_registry():
    from spm_studio.shared.store import ResearchStore
    root=Path(__file__).resolve().parents[1]
    mods,errors=discover_modules([root/'src/spm_studio/builtin_modules'])
    assert len(mods)>=4,errors
    assert 'flake_height' in mods


def test_endpoint_and_redaction():
    assert endpoint('ollama')=='http://127.0.0.1:11434'
    with pytest.raises(ValueError):endpoint('custom','http://malicious.example.com')
    with pytest.raises(ValueError):endpoint('custom','https://test:pass@example.com')
    assert 'secret' not in redact('Authorization: Bearer secret').lower()
    # macOS resolves /tmp to /private/tmp; compare canonical locations.
    assert checked_child(Path('/tmp/root'), Path('/tmp/root/file')) == Path('/tmp/root/file').resolve()
    with pytest.raises(ValueError):checked_child(Path('/tmp/root'),Path('/tmp/root/../private'))


def test_api_provider_requires_key_without_network():
    with pytest.raises(ValueError,match='No API key'):
        request_chat('openai','example',[{'role':'user','content':'hello'}])

