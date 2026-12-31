"""Remote source uploads must exclude real account, broker and hosting state."""
from pathlib import Path
import zipfile

import pytest

from deploy.export_source import export_source


def write(root, name, content='source'):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def test_export_uses_source_allowlist_and_excludes_private_state(tmp_path):
    root = tmp_path / 'workspace'
    allowed = ['breakout_algo.py', '.env.example', 'frontend/package.json',
               'frontend/src/App.jsx', 'frontend/public/brand/icon.png',
               'backend/main.py', 'backend/requirements.txt', 'backend/strategy_guide_defaults.json',
               'backend/strategy_profiles/balanced.json', 'deploy/render_start.py',
               'deploy/local.env.example', 'deploy/oracle.env.example',
               'deploy/spicy-pips-api.service', 'deploy/Caddyfile.oracle',
               'vercel.json', 'render.yaml', '.python-version']
    private = ['credentials.rtf', 'unt.rtf', 'kite_session.json', '.env',
               'frontend/.env', 'frontend/node_modules/package/index.js', 'frontend/dist/index.html',
               'frontend/src/.env', 'backend/private.json', 'backend/account.sqlite3',
               'deploy/mac.env', 'deploy/local.env', 'deploy/kite_owner_credentials',
               'deploy/backup.tar.gz', 'data_cache/backtests/result.json', 'results/signals.csv',
               '.myalgo_demo/portfolio.sqlite3', '.hosting/cloudflared/tunnel.json']
    for name in allowed + private:
        write(root, name)
    destination = tmp_path / 'source.zip'
    assert export_source(root, destination) == sorted(allowed)
    with zipfile.ZipFile(destination) as archive:
        assert sorted(archive.namelist()) == sorted(allowed)


def test_export_rejects_source_symlinks_and_preserves_existing_archive(tmp_path):
    root = tmp_path / 'workspace'
    write(root, 'backend/main.py')
    secret = tmp_path / 'private'
    secret.write_text('not-for-upload')
    (root / 'backend/main.py').unlink()
    (root / 'backend/main.py').symlink_to(secret)
    destination = tmp_path / 'source.zip'
    with pytest.raises(ValueError, match='Source links'):
        export_source(root, destination)
    assert not destination.exists()
    (root / 'backend/main.py').unlink()
    write(root, 'backend/main.py')
    destination.write_text('existing-backup')
    with pytest.raises(FileExistsError):
        export_source(root, destination)
    assert destination.read_text() == 'existing-backup'
