import pytest
from backend.app.core.config import validate_production_origin


@pytest.mark.parametrize('origin,callback', [
    ('http://app.example.com','http://app.example.com/auth/callback'),
    ('https://app.example.com','https://other.example.com/auth/callback'),
    ('https://app.example.com','https://app.example.com/auth/callback?next=other'),
    ('https://localhost','https://localhost/auth/callback'),
])
def test_production_rejects_insecure_or_mismatched_configuration(origin,callback):
    with pytest.raises(ValueError):
        validate_production_origin('production',origin,callback)


def test_production_accepts_explicit_https_origin():
    validate_production_origin('production','https://app.example.com','https://app.example.com/auth/callback')
    validate_production_origin('development','http://localhost:5173','http://localhost:8080/')


def test_response_security_headers(authenticated_client):
    response=authenticated_client.get('/api/tasks')
    assert response.headers['x-frame-options']=='DENY'
    assert response.headers['x-content-type-options']=='nosniff'
    assert response.headers['cache-control']=='no-store'
    assert response.headers['referrer-policy']=='no-referrer'
