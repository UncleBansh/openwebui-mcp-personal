"""Personal credentials for globally configured native MCP servers."""
import asyncio
import os
import json
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from open_webui.env import ENABLE_TOOL_SERVERS, AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL
from open_webui.models.config import Config
from open_webui.utils.access_control import has_connection_access
from open_webui.utils.auth import get_verified_user
from open_webui.personal_mcp_store import Store, LEGACY, marked_headers, fingerprint, variable_headers, legacy_fingerprint, render_headers

router = APIRouter()
NO_CACHE = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
HEADER = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
BLOCKED = {'host','cookie','set-cookie','content-length','transfer-encoding','connection','proxy-authorization','upgrade','te','trailer','expect','accept','content-type','mcp-session-id','mcp-protocol-version','origin'}


def fail(code, detail):
    raise HTTPException(code, detail)


def trusted_http_hosts():
    """Explicit HTTP origins; an omitted port means 80, never any port."""
    allowed = set()
    for entry in os.environ.get('MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS', '').split(','):
        entry = entry.strip()
        if not entry:
            continue
        if any(ch.isspace() or ord(ch) < 33 or ord(ch) >= 127 for ch in entry) or any(ch in entry for ch in '/?#@\\%*'):
            fail(503, 'Invalid MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS entry')
        try:
            parsed = urlsplit('http://' + entry)
            port = parsed.port if parsed.port is not None else 80
            if not parsed.hostname or not 1 <= port <= 65535 or entry.endswith(':'):
                raise ValueError()
            # Reject malformed bracket syntax and non-host characters.
            host = parsed.hostname
            if ':' in host:
                import ipaddress
                ipaddress.IPv6Address(host)
                if not re.fullmatch(r'\[[0-9a-fA-F:.]+\](?::[0-9]+)?', entry):
                    raise ValueError()
            elif not re.fullmatch(r'[A-Za-z0-9._-]+(?::[0-9]+)?', entry):
                raise ValueError()
        except ValueError:
            fail(503, 'Invalid MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS entry')
        allowed.add((host.lower(), port))
    return allowed


def validate(connection):
    info = connection.get('info') or {}
    sid = info.get('id')
    try:
        url = urlsplit(connection.get('url') or '')
        port = url.port
    except ValueError:
        fail(409, 'Invalid MCP endpoint URL')
    headers = connection.get('headers') or {}
    marked = marked_headers(connection)
    if not sid or connection.get('type') != 'mcp' or connection.get('auth_type', 'none') != 'none':
        fail(409, 'Personal MCP requires MCP type and Auth=None')
    if not url.hostname or url.username is not None or url.password is not None or url.fragment or port == 0:
        fail(409, 'Invalid MCP endpoint URL')
    if url.scheme == 'http':
        if (url.hostname.lower(), port if port is not None else 80) not in trusted_http_hosts():
            fail(409, 'HTTP MCP endpoint is not in MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS')
    elif url.scheme != 'https':
        fail(409, 'Personal MCP requires HTTPS or an explicitly trusted HTTP endpoint')
    if url.scheme == 'https' and AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL is False:
        fail(503, 'MCP TLS certificate verification must be enabled')
    if not isinstance(headers, dict) or not marked or not all(isinstance(k, str) for k in headers) or len({k.lower() for k in headers}) != len(headers):
        fail(409, 'Invalid or duplicate MCP header names')
    for k, v in marked.items():
        if not HEADER.fullmatch(k) or k.lower() in BLOCKED or k.lower().startswith('x-openwebui-'):
            fail(409, 'Unsupported credential header name')
        if len(v) > 8192 or v != v.strip() or any(ord(ch) < 32 or ord(ch) >= 127 for ch in v):
            fail(409, 'Invalid credential header template')
    try:
        if not variable_headers(connection):
            raise ValueError()
    except ValueError:
        fail(409, 'Invalid personal credential variable syntax')
    return sid


def store():
    try:
        return Store(os.environ.get('MCP_CREDENTIALS_DB', '/app/backend/data/mcp-credentials.sqlite3'), os.environ['MCP_CREDENTIALS_ENCRYPTION_KEY'])
    except Exception:
        fail(503, 'Personal MCP credential storage unavailable')


async def db_call(method, *args):
    def run():
        return getattr(store(), method)(*args)
    try:
        return await asyncio.to_thread(run)
    except HTTPException:
        raise
    except Exception:
        fail(503, 'Personal MCP credential storage unavailable')


async def available(user):
    if not ENABLE_TOOL_SERVERS:
        return []
    connections = await Config.get('tool_server.connections', [])
    result = []
    for c in connections or []:
        if c.get('type') != 'mcp' or not (c.get('config') or {}).get('enable') or not marked_headers(c):
            continue
        sid = (c.get('info') or {}).get('id')
        if sum((x.get('info') or {}).get('id') == sid and x.get('type') == 'mcp' for x in connections) != 1:
            continue
        if await has_connection_access(user, c):
            result.append(c)
    return result


async def find_connection(user, sid):
    for c in await available(user):
        if (c.get('info') or {}).get('id') == sid:
            validate(c)
            return c
    fail(404, 'MCP connection not available')


async def resolve_personal_headers(connection, request, user, headers):
    marked = marked_headers(connection)
    if not marked:
        return
    sid = validate(connection)
    if not user or not getattr(user, 'id', None):
        fail(401, 'User authentication required')
    current = await find_connection(user, sid)
    fp = fingerprint(connection)
    if fingerprint(current) != fp:
        fail(409, 'MCP connection changed; reload settings')
    names = tuple(variable_headers(current))
    values = await db_call('get_values', user.id, sid, fp, names, legacy_fingerprint(current))
    if any(not values.get(name) for name in names):
        fail(428, 'Configure all personal MCP credentials in Settings')
    try:
        rendered = render_headers(current, values)
    except ValueError:
        fail(409, 'Invalid rendered credential header')
    for name, value in rendered.items():
        for existing in list(headers):
            if existing.lower() == name.lower():
                del headers[existing]
        headers['Authorization' if name.lower() == 'authorization' else name] = value


def response(data):
    return JSONResponse(data, headers=NO_CACHE)


def require_bearer(request):
    # Mutations are not available via ambient cookie-only authentication.
    if not request.headers.get('authorization', '').lower().startswith('bearer '):
        fail(403, 'Bearer session required')


def field_status(fields, configured):
    return {
        'configured': all(name in configured for name in fields),
        'fields': [{'name': name, 'headers': headers, 'configured': name in configured}
                   for name, headers in fields.items()],
    }


async def read_form(request):
    # Do not let validation errors echo submitted secrets in HTTP responses.
    try:
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > 1024 * 1024:
                fail(413, 'Credential request too large')
        body = json.loads(data)
        if not isinstance(body, dict):
            raise ValueError()
        return body
    except HTTPException:
        raise
    except Exception:
        fail(400, 'Invalid credential request')


@router.get('/ui', response_class=HTMLResponse, include_in_schema=False)
async def ui():
    nonce = secrets.token_urlsafe(24)
    html = Path(__file__).with_name('personal_mcp.html').read_text().replace('__NONCE__', nonce)
    return HTMLResponse(html, headers={**NO_CACHE, 'Content-Security-Policy': f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'", 'Referrer-Policy': 'no-referrer'})


@router.get('/servers')
async def servers(user=Depends(get_verified_user)):
    result = []
    for c in await available(user):
        try:
            sid = validate(c)
        except HTTPException:
            continue
        fp = fingerprint(c)
        fields = variable_headers(c)
        values = await db_call('get_values', user.id, sid, fp, tuple(fields), legacy_fingerprint(c))
        result.append({'id': sid, 'name': (c.get('info') or {}).get('name') or sid, 'endpoint': c['url'], 'headers': list(marked_headers(c)), 'fingerprint': fp, **field_status(fields, {k for k, v in values.items() if v})})
    return response(result)


@router.put('/servers/{sid}')
async def save(sid: str, request: Request, user=Depends(get_verified_user)):
    require_bearer(request)
    c = await find_connection(user, sid)
    fp = fingerprint(c)
    fields = variable_headers(c)
    body = await read_form(request)
    if body.get('fingerprint') != fp:
        fail(409, 'MCP connection changed; reload settings')
    # Older UI/API remains usable for a single legacy KEY.
    if set(body) == {'key', 'fingerprint'} and set(fields) == {LEGACY}:
        updates = {LEGACY: body['key']}
    elif set(body) == {'values', 'fingerprint'}:
        updates = body['values']
    else:
        fail(400, 'Invalid credential request')
    if not isinstance(updates, dict) or not updates or set(updates) - set(fields):
        fail(400, 'Unknown or empty credential fields')
    clean = {}
    for name, raw in updates.items():
        if not isinstance(raw, str) or len(raw) > 4096 or any(ord(ch) < 32 or ord(ch) >= 127 for ch in raw):
            fail(400, 'Invalid credential value')
        value = raw.strip()
        if not value:
            fail(400, 'Empty credential value')
        clean[name] = value
    configured = await db_call('save_values', user.id, sid, fp, tuple(fields), legacy_fingerprint(c), clean)
    return response(field_status(fields, configured))


@router.delete('/servers/{sid}')
async def delete(sid: str, request: Request, user=Depends(get_verified_user)):
    require_bearer(request)
    # Deletion remains possible even after an administrator removes access.
    await db_call('delete', user.id, sid)
    return response({'configured': False})


@router.post('/servers/{sid}/test')
async def test(sid: str, request: Request, user=Depends(get_verified_user)):
    require_bearer(request)
    c = await find_connection(user, sid)
    await resolve_personal_headers(c, request, user, {})
    from open_webui.utils.tools import connect_mcp_server
    try:
        async with asyncio.timeout(30):
            result = await connect_mcp_server(request, sid, user, {})
            if result is None:
                fail(404, 'MCP connection not available')
            client, specs = result
            try:
                return response({'ok': True, 'tools': len(specs)})
            finally:
                await client.disconnect()
    except HTTPException:
        raise
    except TimeoutError:
        fail(504, 'MCP connection timed out')
    except Exception:
        fail(502, 'MCP connection failed; check key and endpoint')
