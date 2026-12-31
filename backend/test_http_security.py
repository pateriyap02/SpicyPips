from unittest.mock import Mock

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.http_security import RequestBodyLimit, browser_policy
from backend.main import AuthService, SessionStore, create_app


def test_body_limit_rejects_declared_and_chunked_oversize_without_echoing_input():
    app = FastAPI()
    app.add_middleware(RequestBodyLimit, max_bytes=16)
    calls = []
    @app.post('/echo')
    async def echo(request: Request):
        value = await request.body()
        calls.append(value)
        return {'size': len(value)}
    client = TestClient(app)
    assert client.post('/echo', content=b'valid').json() == {'size': 5}
    for value in [b'secret-value-is-too-large', iter([b'secret-value-', b'is-too-large'])]:
        response = client.post('/echo', content=value)
        assert response.status_code == 413
        assert 'secret-value' not in response.text
    assert calls == [b'valid']


def test_hosted_policy_only_allows_own_scripts_and_configured_provider():
    policy = browser_policy('https://project.supabase.co')
    assert "script-src 'self'" in policy
    assert "script-src 'self' 'unsafe-inline'" not in policy
    assert "connect-src 'self' https://project.supabase.co wss://project.supabase.co" in policy
    assert "frame-ancestors 'none'" in policy
    assert 'service_role' not in policy


def test_hosted_security_compression_and_private_cache(tmp_path, monkeypatch):
    monkeypatch.setenv('PUBLIC_APP_URL', 'https://spicypips.com')
    app = create_app(AuthService(SessionStore(tmp_path / 'session.json')))
    client = TestClient(app, base_url='https://spicypips.com')
    response = client.get('/api/health')
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert response.headers['strict-transport-security'] == 'max-age=31536000'
    assert response.headers['permissions-policy'] == 'camera=(), microphone=(), geolocation=()'
    assert response.headers['cache-control'] == 'no-store'
    assert client.get('/openapi.json').status_code == 404
    app.state.users.identity = Mock(return_value={'role': 'user', 'id': 'alice'})
    app.state.demo_portfolio.transaction = Mock(return_value={'orders': [], 'payload': 'x' * 2000})
    response = client.get('/api/demo-portfolio', headers={'Authorization': 'Bearer verified', 'Accept-Encoding': 'gzip'})
    assert response.headers['content-encoding'] == 'gzip'
    assert response.headers['cache-control'] == 'no-store'
