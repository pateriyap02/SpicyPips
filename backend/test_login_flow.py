import datetime as dt
import json
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from backend.main import create_app
from backend.test_auth import setup, BODY, ACCESS, SECRET, REQUEST
from backend.test_support import sign_in_owner


def begin(client, broker):
    broker.login_url.return_value = 'https://kite.zerodha.com/connect/login?api_key=publicapikey&v=3'
    response = client.post('/api/auth/start', json={k: BODY[k] for k in ('api_key', 'api_secret')})
    assert response.status_code == 200
    assert SECRET not in response.text and ACCESS not in response.text
    flow = parse_qs(urlsplit(response.json()['authorization_url']).query)['flow'][0]
    redirect = client.get('/api/auth/authorize', params={'flow': flow}, follow_redirects=False)
    assert redirect.status_code == 303
    assert 'HttpOnly' in redirect.headers['set-cookie']
    assert 'SameSite=lax' in redirect.headers['set-cookie']
    encoded = parse_qs(urlsplit(redirect.headers['location']).query)['redirect_params'][0]
    assert parse_qs(encoded)['state'] == [flow]
    return flow


def callback(client, flow, **extra):
    return client.get('/api/auth/callback', params={'state': flow, 'request_token': REQUEST,
                     'status': 'success', **extra}, follow_redirects=False)


def test_automatic_callback_exchanges_token_and_returns_no_secrets(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    pending = store.path.parent / '.kite_login_flows' / (flow + '.json')
    assert pending.stat().st_mode & 0o777 == 0o600
    assert SECRET in pending.read_text()
    response = callback(client, flow)
    assert response.status_code == 303
    assert response.headers['location'] == 'http://127.0.0.1:5173/admin?kite_login=success'
    broker.generate_session.assert_called_once_with(REQUEST, api_secret=SECRET)
    assert store.load().access_token == ACCESS
    assert not pending.exists()
    assert ACCESS not in response.text and SECRET not in str(response.headers)
    assert REQUEST not in str(response.headers)


def test_callback_replay_is_rejected_without_second_exchange(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    callback(client, flow)
    response = callback(client, flow)
    assert response.headers['location'].endswith('kite_login=invalid_state')
    assert broker.generate_session.call_count == 1


def test_callback_rejects_wrong_state_and_missing_cookie(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    response = callback(client, '0' * 64)
    assert response.headers['location'].endswith('kite_login=invalid_state')
    broker.generate_session.assert_not_called()
    from backend.login_flow import FLOW_COOKIE
    for cookie in list(client.cookies.jar):
        if cookie.name == FLOW_COOKIE:
            client.cookies.delete(cookie.name, domain=cookie.domain, path=cookie.path)
    response = callback(client, flow)
    assert response.headers['location'].endswith('kite_login=invalid_state')
    broker.generate_session.assert_not_called()


def test_expired_pending_flow_is_purged(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    pending = store.path.parent / '.kite_login_flows' / (flow + '.json')
    data = json.loads(pending.read_text())
    data['expires_at'] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)).isoformat()
    pending.write_text(json.dumps(data))
    response = callback(client, flow)
    assert response.headers['location'].endswith('kite_login=expired')
    assert not pending.exists()
    broker.generate_session.assert_not_called()


def test_pending_signin_survives_backend_reload(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    with TestClient(create_app(service), base_url='http://127.0.0.1:8000') as restarted:
        restarted.cookies.update(client.cookies)
        response = callback(restarted, flow)
    assert response.headers['location'].endswith('kite_login=success')
    assert store.load().access_token == ACCESS


def test_denied_login_deletes_pending_secret_without_exchange(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    response = callback(client, flow, status='error')
    assert response.headers['location'].endswith('kite_login=cancelled')
    assert not (store.path.parent / '.kite_login_flows' / (flow + '.json')).exists()
    broker.generate_session.assert_not_called()


def test_nested_redirect_params_are_supported(setup):
    client, service, store, broker, factory = setup
    flow = begin(client, broker)
    response = client.get('/api/auth/callback', params={'redirect_params': 'state=' + flow,
                         'request_token': REQUEST, 'status': 'success'}, follow_redirects=False)
    assert response.headers['location'].endswith('kite_login=success')


def test_untrusted_origin_cannot_start_login(setup):
    client, service, store, broker, factory = setup
    response = client.post('/api/auth/start', json={k: BODY[k] for k in ('api_key', 'api_secret')},
                           headers={'Origin': 'https://untrusted.example'})
    assert response.status_code == 403
    assert not list((store.path.parent / '.kite_login_flows').glob('*.json'))


def test_local_frontend_can_complete_public_callback_without_public_admin_cookie(setup, monkeypatch):
    from backend.admin_access import COOKIE as ADMIN_COOKIE
    from backend.login_flow import FLOW_COOKIE
    client, service, store, broker, factory = setup
    monkeypatch.setenv('PUBLIC_APP_URL', 'https://myalgo.example')
    broker.login_url.return_value = 'https://kite.zerodha.com/connect/login?v=3'
    with TestClient(create_app(service), base_url='https://127.0.0.1:8000',
                    headers={'Origin': 'http://127.0.0.1:5173'}) as browser:
        sign_in_owner(browser)
        result = browser.post('/api/auth/start', json={key: BODY[key] for key in ('api_key', 'api_secret')})
        assert result.status_code == 200
        authorization_url = result.json()['authorization_url']
        assert authorization_url.startswith('https://myalgo.example/api/auth/authorize?')
        flow = parse_qs(urlsplit(authorization_url).query)['flow'][0]
        assert not any(cookie.name == ADMIN_COOKIE and cookie.domain == 'myalgo.example' for cookie in browser.cookies.jar)
        authorization = browser.get(authorization_url, follow_redirects=False)
        assert authorization.status_code == 303
        assert any(cookie.name == FLOW_COOKIE and cookie.domain == 'myalgo.example' for cookie in browser.cookies.jar)
        response = browser.get('https://myalgo.example/api/auth/callback',
            params={'state': flow, 'request_token': REQUEST, 'status': 'success'},
            headers={'Origin': 'https://kite.zerodha.com'}, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers['location'] == 'http://127.0.0.1:5173/admin?kite_login=success'
        assert store.load().access_token == ACCESS
        broker.generate_session.assert_called_once_with(REQUEST, api_secret=SECRET)
        assert browser.get('https://myalgo.example/api/terminal').status_code == 401


def test_unauthenticated_bridge_rejects_missing_or_forged_flow_without_exchanging_token(setup):
    client, service, store, broker, factory = setup
    with TestClient(create_app(service), base_url='http://127.0.0.1:8000') as anonymous:
        authorization = anonymous.get('/api/auth/authorize', params={'flow': 'a' * 64}, follow_redirects=False)
        assert authorization.status_code == 303
        assert authorization.headers['location'].endswith('kite_login=expired')
        rejected = anonymous.get('/api/auth/callback', params={'state': 'a' * 64,
            'request_token': REQUEST}, follow_redirects=False)
        assert rejected.status_code == 303
        assert rejected.headers['location'].endswith('kite_login=invalid_state')
        assert anonymous.post('/api/auth/start', json={key: BODY[key] for key in ('api_key', 'api_secret')},
                              headers={'Origin': 'http://127.0.0.1:5173'}).status_code == 401
    broker.generate_session.assert_not_called()
