from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from backend.user_access import UserAccess


@pytest.fixture
def users(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'sb_publishable_example')
    return UserAccess()


def test_user_token_is_verified_by_provider_and_metadata_cannot_grant_admin(users):
    response = Mock(status_code=200)
    response.json.return_value = {'id': 'b9d87618-ac7c-44d3-8a0d-1e6111eb1e90', 'email': 'user@example.com', 'email_confirmed_at': '2026-11-12T00:00:00Z', 'app_metadata': {'provider': 'google'}, 'user_metadata': {'role': 'admin'}}
    request = Mock(headers={'authorization': 'Bearer customer-token'})
    with patch('backend.user_access.requests.get', return_value=response) as get:
        result = users.identity(request)
        assert result['role'] == 'user'
        assert result['email_verified'] is True
        assert result['providers'] == ['google']
        assert users.identity(request) == result
        assert get.call_count == 1
        assert get.call_args.kwargs['headers']['Authorization'] == 'Bearer customer-token'
    assert 'customer-token' not in users.cache


def test_expired_or_missing_provider_token_fails_closed(users):
    assert users.identity(Mock(headers={})) is None
    with patch('backend.user_access.requests.get', return_value=Mock(status_code=401)):
        assert users.identity(Mock(headers={'authorization': 'Bearer expired'})) is None


def test_provider_outage_does_not_authenticate(users):
    import requests
    with patch('backend.user_access.requests.get', side_effect=requests.Timeout):
        with pytest.raises(HTTPException) as exc:
            users.identity(Mock(headers={'authorization': 'Bearer user-token'}))
        assert exc.value.status_code == 503


def test_disabled_login_and_secret_key_rejection(monkeypatch):
    monkeypatch.delenv('SUPABASE_URL', raising=False)
    monkeypatch.delenv('SUPABASE_PUBLISHABLE_KEY', raising=False)
    assert UserAccess().config()['configured'] is False
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'sb_secret_must_not_be_public')
    with pytest.raises(ValueError):
        UserAccess()
