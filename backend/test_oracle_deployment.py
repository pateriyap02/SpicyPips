"""Verify the private listener and the authentication boundary behind Caddy."""
from fastapi.testclient import TestClient

from backend.test_proxy_hosting import FRONTEND, EMAIL, PASSWORD, proxy_app
from deploy.oracle_start import server_command


def test_oracle_api_is_reachable_only_through_local_proxy():
    command = server_command('/server/python')
    assert command[command.index('--host') + 1] == '127.0.0.1'
    assert command[command.index('--workers') + 1] == '1'


def test_caddy_upstream_keeps_frontend_session_and_origin_boundary(proxy_app):
    app, _, _ = proxy_app
    # Caddy rewrites only the upstream Host. The browser stays on Vercel.
    with TestClient(app, base_url=FRONTEND,
                    headers={'Host': '127.0.0.1:8000', 'Origin': FRONTEND}) as browser:
        response = browser.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD})
        assert response.status_code == 200
        assert 'Secure' in response.headers['set-cookie']
        assert 'HttpOnly' in response.headers['set-cookie']
        assert browser.get('/api/admin/session').json()['authenticated']
        assert browser.get('/api/auth/status').status_code == 200
        response = browser.post('/api/admin/logout', headers={'Origin': 'https://attacker.example'})
        assert response.status_code == 403
        assert browser.get('/api/admin/session').json()['authenticated']
