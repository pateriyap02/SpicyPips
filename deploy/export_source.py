"""Export only application source and published assets, never local runtime data."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import zipfile


ROOT_FILES = {
    '.gitignore', '.dockerignore', '.vercelignore', '.env.example', '.python-version',
    'README.md', 'CODE_MAP.md', 'breakout_algo.py', 'trade_management.py',
    'dev.py', 'render.yaml', 'vercel.json',
}
PUBLIC_BACKEND_JSON = {
    'high_probability_defaults.json', 'high_probability_calibration.json',
    'strategy_guide_defaults.json',
}
SOURCE_SUFFIXES = {'.py', '.js', '.jsx', '.css', '.html', '.md', '.sql', '.json', '.yaml', '.yml', '.conf', '.example'}
PUBLIC_SUFFIXES = {'.svg', '.png', '.jpg', '.jpeg', '.webp', '.ico', '.mp4', '.woff', '.woff2', '.json', '.txt'}
OMIT_PARTS = {'node_modules', 'dist', '__pycache__', 'migration-backups', 'data_cache', 'results'}


def include_source(path: Path) -> bool:
    """Explicit source layout is safer than archiving an entire private workspace."""
    if len(path.parts) == 1:
        return path.name in ROOT_FILES
    if any(part.startswith('.') or part in OMIT_PARTS for part in path.parts):
        return False
    section = path.parts[0]
    if section == 'backend':
        return (path.suffix == '.py' or path.name in {'requirements.txt', 'requirements-dev.txt'}
                or (len(path.parts) == 2 and path.name in PUBLIC_BACKEND_JSON)
                or (path.parts[1] == 'strategy_profiles' and path.suffix == '.json'))
    if section == 'frontend':
        if len(path.parts) == 2:
            return path.name in {'package.json', 'package-lock.json', 'index.html', 'vite.config.js', 'README.md'}
        if path.parts[1] == 'src':
            return path.suffix in SOURCE_SUFFIXES | PUBLIC_SUFFIXES
        if path.parts[1] == 'public':
            return path.suffix in PUBLIC_SUFFIXES
        return False
    if section == 'deploy':
        return (path.suffix in SOURCE_SUFFIXES | {'.service'}
                or path.name in {'Dockerfile', 'Caddyfile', 'Caddyfile.staging', 'Caddyfile.oracle'})
    if section == 'supabase':
        return path.suffix in {'.sql', '.md'}
    return False


def export_source(root: Path, destination: Path) -> list[str]:
    root = root.resolve()
    destination = destination.resolve()
    paths = []
    for directory, names, files in os.walk(root, followlinks=False):
        folder = Path(directory)
        names[:] = [name for name in names if not name.startswith('.') and name not in OMIT_PARTS
                    and (folder != root or name in {'backend', 'frontend', 'deploy', 'supabase'})]
        for name in names:
            if (folder / name).is_symlink():
                raise ValueError(f'Source links are not exported: {(folder / name).relative_to(root)}')
        for name in files:
            path = folder / name
            relative = path.relative_to(root)
            if not include_source(relative):
                continue
            # A source symlink must never copy a private file from elsewhere.
            if path.is_symlink():
                raise ValueError(f'Source links are not exported: {relative}')
            if path.is_file():
                paths.append((relative.as_posix(), path))
    if not paths:
        raise ValueError('No application source was found.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidentally overwriting an existing backup.
    with zipfile.ZipFile(destination, mode='x', compression=zipfile.ZIP_DEFLATED) as archive:
        destination.chmod(0o600)
        for name, path in sorted(paths):
            archive.write(path, name)
    return [name for name, _ in sorted(paths)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        names = export_source(Path(__file__).resolve().parents[1], args.destination)
    except (OSError, ValueError, zipfile.BadZipFile):
        parser.exit(1, 'Source export failed. Check source links and choose a new output filename.\n')
    print(f'Exported {len(names)} application files. Credentials, databases and saved results are excluded.')


if __name__ == '__main__':
    main()
