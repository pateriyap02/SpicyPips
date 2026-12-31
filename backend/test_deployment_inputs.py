"""Check build inputs without needing a Docker daemon or any private settings."""
from pathlib import Path
import re


def test_container_frontend_receives_shared_json_imports():
    dockerfile = Path('deploy/Dockerfile').read_text()
    for path in Path('frontend/src').glob('*.jsx'):
        if '.test.' in path.name:
            continue
        for name in re.findall(r"from ['\"]../../backend/([^'\"]+\.json)['\"]", path.read_text()):
            assert f'backend/{name}' in dockerfile, f'Container build is missing {name}'
            assert (Path('backend') / name).is_file()


def test_remote_build_context_excludes_account_and_host_secrets():
    lines = set(Path('.dockerignore').read_text().splitlines())
    for entry in ['.hosting/', 'deploy/mac.env', '**/*.env', '.myalgo_demo/', '.myalgo_admin/',
                  '.myalgo_users/', '**/*.sqlite3*', 'credentials.*', 'kite_session.json']:
        assert entry in lines


def test_frontend_server_only_falls_back_for_real_browser_routes():
    config = Path('deploy/nginx.conf').read_text()
    assert 'try_files $uri $uri/ /index.html' not in config
    assert 'location = /terminal' in config
    assert 'location / { try_files $uri =404; }' in config
    assert 'client_max_body_size 3m' in config
