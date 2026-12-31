"""Verify the split-host frontend never falls back to an unsafe API deployment."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from deploy.configure_vercel import BROWSER_ROUTES, HTML_ROUTES, configure, validate_config


@pytest.fixture
def config_file(tmp_path):
    target = tmp_path / 'vercel.json'
    target.write_bytes(Path('vercel.json').read_bytes())
    return target


def test_unconfigured_frontend_cannot_pass_deployment_preflight(config_file):
    config = json.loads(config_file.read_text())
    config['rewrites'][0]['destination'] = 'https://configure-backend.invalid/api/:path*'
    with pytest.raises(ValueError, match='placeholder'):
        validate_config(config)


def test_configured_proxy_preserves_api_and_only_rewrites_real_browser_routes(config_file):
    config = configure(config_file, backend_url='https://spicy-api.onrender.com/',
                       supabase_url='https://public-project.supabase.co')
    assert validate_config(config) == 'https://spicy-api.onrender.com'
    assert config['rewrites'][0] == {'source': '/api/:path*',
                                    'destination': 'https://spicy-api.onrender.com/api/:path*'}
    assert {route['source'] for route in config['rewrites'][1:]} == set(BROWSER_ROUTES)
    assert all(route['destination'] == '/index.html' for route in config['rewrites'][1:])
    assert all(route['source'] not in ('/:path*', '/(.*)', '/assets/:path*') for route in config['rewrites'])
    saved = config_file.read_bytes()
    configure(config_file)
    assert config_file.read_bytes() == saved


@pytest.mark.parametrize('origin', [
    'http://api.onrender.com', 'https://username:password@api.onrender.com',
    'https://api.onrender.com/api', 'https://api.onrender.com?key=secret',
    'https://api.onrender.com#fragment', 'https://api.onrender.com?',
    'https://api.onrender.com\\@untrusted.example', 'https://api.onrender.com\n',
    'https://localhost', 'https://127.0.0.1', 'https://10.0.0.1',
    'https://configure-backend.invalid', 'https://api..onrender.com',
])
def test_invalid_backend_origins_are_rejected_without_writing(config_file, origin):
    before = config_file.read_bytes()
    with pytest.raises(ValueError):
        configure(config_file, backend_url=origin)
    assert config_file.read_bytes() == before


def test_supabase_policy_is_exact_and_api_logo_sandbox_stays_upstream(config_file):
    config = configure(config_file, backend_url='https://api.example.com',
                       supabase_url='https://project.supabase.co')
    browser = {rule['source']: rule['headers'] for rule in config['headers'] if rule['source'] in HTML_ROUTES}
    assert set(browser) == set(HTML_ROUTES)
    for headers in browser.values():
        values = {item['key']: item['value'] for item in headers}
        assert values['Cache-Control'] == 'no-store'
        assert "connect-src 'self' https://project.supabase.co wss://project.supabase.co;" in values['Content-Security-Policy']
        assert 'https://*.supabase.co' not in values['Content-Security-Policy']
        assert "script-src 'self';" in values['Content-Security-Policy']
    assert all(header['key'].lower() != 'content-security-policy'
               for rule in config['headers'] if rule['source'] not in HTML_ROUTES
               for header in rule['headers'])
    assert next(rule for rule in config['headers'] if rule['source'] == '/api/:path*')['headers'] == [
        {'key': 'Cache-Control', 'value': 'no-store'}]


@pytest.mark.parametrize('mutation', ['api-prefix', 'catchall', 'functions', 'backend-output', 'global-csp'])
def test_preflight_rejects_backend_packaging_or_unsafe_proxy_changes(config_file, mutation):
    config = configure(config_file, backend_url='https://api.example.com')
    if mutation == 'api-prefix':
        config['rewrites'][0]['destination'] = 'https://api.example.com/:path*'
    elif mutation == 'catchall':
        config['rewrites'].append({'source': '/:path*', 'destination': '/index.html'})
    elif mutation == 'functions':
        config['functions'] = {'backend/main.py': {'runtime': 'python'}}
    elif mutation == 'backend-output':
        config['outputDirectory'] = '.'
    else:
        config['headers'].append({'source': '/:path*', 'headers': [
            {'key': 'Content-Security-Policy', 'value': "default-src 'self'"}]})
    with pytest.raises(ValueError):
        validate_config(config)


def test_cli_configuration_error_does_not_echo_pasted_credentials():
    response = subprocess.run([sys.executable, 'deploy/configure_vercel.py', '--backend-url',
                               'https://private-user:private-secret@api.example.com'],
                              capture_output=True, text=True)
    assert response.returncode == 1
    assert 'private-user' not in response.stdout + response.stderr
    assert 'private-secret' not in response.stdout + response.stderr
    assert 'Vercel setup is incomplete' in response.stderr


def test_vercel_upload_excludes_private_data_but_retains_shared_public_json():
    patterns = set(Path('.vercelignore').read_text().splitlines())
    for pattern in ['**/*.env', 'credentials.*', 'kite_session.json', '**/*.sqlite3*',
                    '.myalgo_demo/', '.hosting/', 'data_cache/', 'results/']:
        assert pattern in patterns
    assert 'backend/' not in patterns
    assert 'backend/*.json' not in patterns


def test_vercel_ignore_patterns_preserve_published_media_and_shared_json(tmp_path):
    # Vercel uses Git-style ignore rules. Check their effect rather than only
    # asserting pattern spelling: an unanchored *.jpg hides published portraits.
    required = [
        'frontend/public/about/author-night.jpg',
        'frontend/public/about/pratham-pateriya.jpg',
        'frontend/public/about/support-upi-qr.png',
        'frontend/public/brand/spicy-pips-icon.png',
        'frontend/public/brand/spicy-pips-wordmark-dark.png',
        'frontend/public/brand/spicy-pips-wordmark-light.png',
        'backend/high_probability_defaults.json',
        'backend/strategy_guide_defaults.json',
        'backend/strategy_profiles/balanced.json',
        'deploy/configure_vercel.py',
    ]
    excluded = [
        'credentials.rtf', 'kite_session.json', 'market-terminal-preview.jpg',
        'deploy/local.env', '.myalgo_demo/portfolio.sqlite3', '.hosting/private.log',
        'spicy-pips-source.zip', 'deploy/archives/spicy-pips-source.zip',
    ]
    assert all(Path(name).is_file() for name in required)
    subprocess.run(['git', 'init', '--quiet', '--template=', str(tmp_path)], check=True,
                   capture_output=True, text=True)
    (tmp_path / '.gitignore').write_text(Path('.vercelignore').read_text())
    for name in [*required, *excluded]:
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.touch()
    result = subprocess.run(['git', '-c', 'core.excludesFile=/dev/null', 'check-ignore',
                             '--no-index', '--stdin'], cwd=tmp_path,
                            input='\n'.join([*required, *excluded]) + '\n',
                            capture_output=True, text=True)
    assert result.returncode == 0
    assert set(result.stdout.splitlines()) == set(excluded)
