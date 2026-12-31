"""Run the Oracle backend on loopback with state outside the source checkout."""
from __future__ import annotations

import os
from pathlib import Path
import sys

from deploy.render_start import prepare_storage, runtime_environment, uvicorn_command


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path('/var/lib/spicypips')


def server_command(python=sys.executable):
    command = uvicorn_command('8000', python=python)
    command[command.index('--host') + 1] = '127.0.0.1'
    return command


def main():
    try:
        environment = runtime_environment(DATA_DIR, os.environ)
        # Render-specific settings must not expand the Oracle host allowlist.
        environment.pop('RENDER_EXTERNAL_HOSTNAME', None)
        if not environment.get('PUBLIC_APP_URL', '').startswith('https://'):
            raise ValueError('Set PUBLIC_APP_URL to the canonical HTTPS frontend origin.')
        prepare_storage(ROOT, DATA_DIR)
    except (OSError, ValueError) as error:
        print(f'Oracle API startup stopped: {error}', file=sys.stderr)
        return 1
    command = server_command()
    os.chdir(ROOT)
    os.execve(command[0], command, environment)


if __name__ == '__main__':
    sys.exit(main())
