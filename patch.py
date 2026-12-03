"""Fail closed if the expected upstream integration points changed."""
import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
tools = root / 'utils/tools.py'
main = root / 'main.py'
client = root / 'utils/mcp/client.py'
s = tools.read_text()
m = main.read_text()
c = client.read_text()
if 'await connect_mcp_server(' not in (root / 'utils/middleware.py').read_text():
    raise SystemExit('Unsupported chat MCP resolution path')
if not all(x in c for x in ('httpx2', 'streamable_http_client', 'same-origin')):
    raise SystemExit('Unsupported MCP transport: review redirect/TLS behavior before patching')
tree = ast.parse(s)
func = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'build_tool_server_headers']
if len(func) != 1 or not {'connection', 'request', 'user'} <= {a.arg for a in func[0].args.args}:
    raise SystemExit('Unsupported tools.py: build_tool_server_headers signature')
returns = [n for n in ast.walk(func[0]) if isinstance(n, ast.Return)]
if len(returns) != 1 or ast.unparse(returns[0].value) != '(headers, cookies)' or returns[0].col_offset != 4:
    raise SystemExit('Unsupported tools.py: header return changed')
if 'await build_tool_server_headers(' not in s or 'async def connect_mcp_server(' not in s:
    raise SystemExit('Unsupported tools.py: MCP connection path changed')
anchor = [line for line in m.splitlines() if line.startswith('app.include_router(tools.router,')]
if len(anchor) != 1:
    raise SystemExit('Unsupported main.py: tools router mount changed')
if 'from open_webui.personal_mcp' in s or 'from open_webui.personal_mcp' in m:
    raise SystemExit('Patch already present')
lines = s.splitlines(keepends=True)
lines.insert(returns[0].lineno-1, '    from open_webui.personal_mcp import resolve_personal_headers\n    await resolve_personal_headers(connection, request, user, headers)\n')
s = ''.join(lines)
m = m.replace(anchor[0], anchor[0] + '\nfrom open_webui.personal_mcp import router as personal_mcp_router\napp.include_router(personal_mcp_router, prefix="/api/v1/mcp-credentials", tags=["personal-mcp"])', 1)
compile(s, str(tools), 'exec'); compile(m, str(main), 'exec')
tools.write_text(s); main.write_text(m)
print('Personal MCP patch applied successfully')
