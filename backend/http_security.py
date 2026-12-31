"""Bound request bodies before JSON parsing, and define the hosted browser policy."""
from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_REQUEST_BYTES = 3 * 1024 * 1024


class RequestBodyLimit:
    def __init__(self, app, max_bytes=MAX_REQUEST_BYTES):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        for key, value in scope.get('headers', []):
            if key == b'content-length':
                try:
                    length = int(value)
                    if length < 0:
                        raise ValueError
                except ValueError:
                    return await JSONResponse({'detail': 'Invalid request length.'}, status_code=400)(scope, receive, send)
                if length > self.max_bytes:
                    return await JSONResponse({'detail': 'Request is too large. Maximum size is 3 MB.'}, status_code=413)(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            if message['type'] == 'http.request':
                total += len(message.get('body', b''))
                if total > self.max_bytes:
                    raise HTTPException(413, 'Request is too large. Maximum size is 3 MB.')
            return message

        await self.app(scope, limited_receive, send)


def browser_policy(supabase_url=''):
    connections = ["'self'"]
    if supabase_url:
        project = urlsplit(supabase_url)
        # Only the public project origin is included, never URL credentials or paths.
        host = project.hostname
        if host:
            authority = f'[{host}]' if ':' in host else host
            if project.port:
                authority += f':{project.port}'
            connections += [f'https://{authority}', f'wss://{authority}']
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https://googleusercontent.com https://*.googleusercontent.com; "
            f"connect-src {' '.join(connections)}; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
