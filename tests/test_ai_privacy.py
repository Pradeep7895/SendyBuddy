from unittest.mock import MagicMock
import pytest
from backend.app.core.config import settings
from backend.app.core.ai_privacy import approved_destination, external_ai_allowed, inference_consent
from backend.app.core.exceptions import AIUnavailableError
from backend.app.graph import llm
from backend.app.utils import ai_client as singleton
from backend.app.utils.ai_client import GenerativeEngineClient


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(settings, 'EXTERNAL_AI_ENABLED', True)
    monkeypatch.setattr(settings, 'EXTERNAL_AI_ALLOWED_ORIGINS', 'https://model.example.invalid')
    monkeypatch.setattr(settings, 'GENERATIVE_ENGINE_URL', 'https://model.example.invalid/v1')
    monkeypatch.setattr(settings, 'GENERATIVE_ENGINE_API_KEY', 'synthetic-test-value')


def test_request_consent_is_scoped_and_resets_after_failure(enabled):
    assert not external_ai_allowed()
    with pytest.raises(RuntimeError), inference_consent(True):
        assert external_ai_allowed()
        with inference_consent(False):
            assert not external_ai_allowed()
        raise RuntimeError('test')
    assert not external_ai_allowed()


@pytest.mark.parametrize('url', ['http://model.example.invalid/v1', 'https://other.example.invalid/v1',
    'https://model.example.invalid.evil.invalid/v1', 'https://user@model.example.invalid/v1',
    'https://model.example.invalid/v1?secret=value', 'https://model.example.invalid:8443/v1'])
def test_unapproved_destinations_fail_closed(enabled, monkeypatch, url):
    monkeypatch.setattr(settings, 'GENERATIVE_ENGINE_URL', url)
    assert approved_destination() is None
    with inference_consent(True):
        assert llm.get_llm() is None


def test_disabled_installation_cannot_be_overridden_by_request(enabled, monkeypatch):
    monkeypatch.setattr(settings, 'EXTERNAL_AI_ENABLED', False)
    with inference_consent(True):
        assert not external_ai_allowed()
        assert llm.get_llm() is None


def test_both_clients_block_without_consent(enabled, monkeypatch):
    constructor = MagicMock(side_effect=AssertionError('Must not construct model client'))
    monkeypatch.setattr(llm, 'ChatOpenAI', constructor)
    assert llm.get_llm() is None
    client = GenerativeEngineClient.__new__(GenerativeEngineClient)
    client._client = MagicMock()
    with pytest.raises(AIUnavailableError):
        client.generate([{'role': 'user', 'content': 'private synthetic content'}])
    client._client.chat.completions.create.assert_not_called()


def test_approved_langchain_client_disables_redirects(enabled, monkeypatch):
    constructor = MagicMock()
    monkeypatch.setattr(llm, 'ChatOpenAI', constructor)
    with inference_consent(True):
        llm.get_llm()
    options = constructor.call_args.kwargs
    assert options['http_client'].follow_redirects is False
    assert options['http_async_client'].follow_redirects is False
    options['http_client'].close()


def test_compose_consent_is_explicit_and_strict(authenticated_client, enabled, monkeypatch):
    from backend.app.api.endpoints import emails
    seen = []
    def draft(**kwargs):
        seen.append(external_ai_allowed())
        return {'draft': 'synthetic', 'mode': 'template_fallback'}
    monkeypatch.setattr(emails.smart_reply_generator, 'compose_draft_from_subject', draft)
    for payload in ({'subject': 'Test'}, {'subject': 'Test', 'external_ai_consent': True}, {'subject': 'Test'}):
        assert authenticated_client.post('/api/compose', json=payload).status_code == 200
    assert seen == [False, True, False]
    assert authenticated_client.post('/api/compose', json={'subject': 'Test', 'external_ai_consent': 'true'}).status_code == 422


def test_local_analysis_and_draft_never_invoke_provider(authenticated_client, enabled, monkeypatch):
    monkeypatch.setattr(llm, 'ChatOpenAI', MagicMock(side_effect=AssertionError('External model used')))
    provider = MagicMock()
    monkeypatch.setattr(singleton, '_client', provider)
    result = authenticated_client.post('/api/process', json={'email_data': {'subject': 'Hello', 'body': 'Hello from a synthetic test', 'sender': 'sender@example.com'}})
    assert result.status_code == 200
    draft = authenticated_client.post('/api/compose', json={'subject': 'Hello'})
    assert draft.status_code == 200
    assert draft.json()['mode'] == 'template_fallback'
    provider.chat.completions.create.assert_not_called()
