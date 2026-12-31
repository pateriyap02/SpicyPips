#!/usr/bin/env python3
"""Configure and check the public, static-only Vercel frontend deployment."""

import argparse
import ipaddress
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BROWSER_ROUTES = ('/', '/admin', '/terminal', '/about')
HTML_ROUTES = (*BROWSER_ROUTES, '/index.html')
BUILD_COMMAND = 'python3 deploy/configure_vercel.py --check && npm --prefix frontend run build'
INSTALL_COMMAND = 'npm --prefix frontend ci'
API_SOURCE = '/api/:path*'
API_SUFFIX = '/api/:path*'


def https_origin(value):
    """Accept an explicit public HTTPS origin, without credentials or URL paths."""
    if not isinstance(value, str) or not value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError('Use a public HTTPS origin without spaces.')
    if any(c in value for c in ('\\', '?', '#')):
        raise ValueError('Use an HTTPS origin without a query, fragment or backslash.')
    try:
        parsed = urlsplit(value)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        raise ValueError('Use a valid public HTTPS origin.') from None
    if (parsed.scheme != 'https' or not host or parsed.username is not None
            or parsed.password is not None or parsed.path not in ('', '/')
            or parsed.query or parsed.fragment):
        raise ValueError('Use an HTTPS origin without credentials, a path, query or fragment.')
    host = host.lower()
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.invalid')):
        raise ValueError('Replace the placeholder with the actual public backend origin.')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or '.' not in host or any(
                not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                for label in host.split('.')):
            raise ValueError('Use a valid public hostname.') from None
    else:
        if not address.is_global:
            raise ValueError('Use a public backend origin, not a private or loopback address.')
    authority = f'[{host}]' if ':' in host else host
    if port is not None and port != 443:
        authority += f':{port}'
    return 'https://' + authority


def browser_policy(supabase_url=None):
    connections = ["'self'"]
    if supabase_url:
        origin = https_origin(supabase_url)
        connections.extend((origin, 'wss://' + origin.removeprefix('https://')))
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https://googleusercontent.com https://*.googleusercontent.com; "
            f"connect-src {' '.join(connections)}; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")


def validate_config(config):
    if (not isinstance(config, dict) or config.get('framework', 'missing') is not None
            or config.get('outputDirectory') != 'frontend/dist'
            or config.get('buildCommand') != BUILD_COMMAND
            or config.get('installCommand') != INSTALL_COMMAND
            or any(key in config for key in ('functions', 'builds', 'services', 'routes'))):
        raise ValueError('Keep Vercel configured as a static frontend with the repository-root build commands.')
    rewrites = config.get('rewrites', [])
    expected_sources = [API_SOURCE, *BROWSER_ROUTES]
    if (not isinstance(rewrites, list)
            or any(not isinstance(route, dict) for route in rewrites)
            or [route.get('source') for route in rewrites] != expected_sources
            or any(route.get('destination') != '/index.html' for route in rewrites[1:])):
        raise ValueError('Keep the API proxy first and use only the explicit browser-route fallbacks.')
    destination = rewrites[0].get('destination')
    if not isinstance(destination, str) or not destination.endswith(API_SUFFIX):
        raise ValueError('The backend rewrite must preserve the complete /api/:path* prefix.')
    origin = https_origin(destination.removesuffix(API_SUFFIX))
    if destination != origin + API_SUFFIX:
        raise ValueError('Use the canonical HTTPS backend origin in the API rewrite.')
    # A frontend-wide CSP would overwrite the stronger sandbox on API SVG logos.
    rules = config.get('headers', [])
    if not isinstance(rules, list):
        raise ValueError('Use a list of explicit frontend response-header rules.')
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get('headers', []), list):
            raise ValueError('Use valid frontend response-header rules.')
        for header in rule.get('headers', []):
            if (not isinstance(header, dict) or not isinstance(header.get('key'), str)
                    or not isinstance(header.get('value'), str)):
                raise ValueError('Use valid frontend response-header values.')
            if header.get('key', '').lower() == 'content-security-policy' and rule.get('source') not in HTML_ROUTES:
                raise ValueError('Apply the frontend browser policy only to explicit HTML routes.')
    return origin


def configure(path, *, backend_url=None, supabase_url=None):
    """Update public origins only; this file never reads or writes credentials."""
    path = Path(path)
    config = json.loads(path.read_text())
    if not isinstance(config, dict):
        raise ValueError('The Vercel configuration must be a JSON object.')
    if backend_url is not None:
        origin = https_origin(backend_url)
        rewrites = config.get('rewrites', [])
        if (not isinstance(rewrites, list) or not rewrites or not isinstance(rewrites[0], dict)
                or rewrites[0].get('source') != API_SOURCE):
            raise ValueError('The first rewrite must be the API proxy.')
        rewrites[0]['destination'] = origin + API_SUFFIX
    validate_config(config)
    if supabase_url is not None:
        policy = browser_policy(supabase_url)
        for rule in config.get('headers', []):
            if rule.get('source') in HTML_ROUTES:
                for header in rule.get('headers', []):
                    if header.get('key', '').lower() == 'content-security-policy':
                        header['value'] = policy
    validate_config(config)
    if backend_url is not None or supabase_url is not None:
        path.write_text(json.dumps(config, indent=2) + '\n')
    return config


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend-url', help='Actual Render HTTPS origin; this value is public, not a secret.')
    parser.add_argument('--supabase-url', help='Public Supabase project origin for Google sign-in connections.')
    parser.add_argument('--check', action='store_true', help='Check the saved config without changing it.')
    args = parser.parse_args(argv)
    if args.check and (args.backend_url is not None or args.supabase_url is not None):
        parser.error('Use --check separately from configuration options.')
    if not args.check and args.backend_url is None and args.supabase_url is None:
        parser.error('Provide --backend-url, --supabase-url, or --check.')
    try:
        configure(PROJECT_ROOT / 'vercel.json', backend_url=args.backend_url, supabase_url=args.supabase_url)
    except (OSError, ValueError, TypeError, KeyError):
        # A malformed config may contain private pasted text; do not echo it.
        print('Vercel setup is incomplete. Configure the actual HTTPS backend origin and keep the static frontend routing. See deploy/VERCEL-RENDER.md.', file=sys.stderr)
        return 1
    print('Vercel frontend configuration checked.' if args.check else 'Vercel public frontend configuration updated and checked.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
