"""Install v0.3 backend or upgrade the exact previous backend in place."""
import hashlib
import pathlib
import shutil
import subprocess
import sys

root = pathlib.Path(sys.argv[1])
source = pathlib.Path(__file__).parent
files = ('personal_mcp.py', 'personal_mcp_store.py', 'personal_mcp.html')
header_hook = 'await resolve_personal_headers(connection, request, user, headers)'
router_hook = 'app.include_router(personal_mcp_router, prefix="/api/v1/mcp-credentials", tags=["personal-mcp"])'
tools = (root / 'utils/tools.py').read_text()
main = (root / 'main.py').read_text()
if header_hook in tools or router_hook in main or any((root / f).exists() for f in files):
    if (tools.count(header_hook) != 1 or main.count(router_hook) != 1
        or 'from open_webui.personal_mcp import resolve_personal_headers' not in tools
        or 'from open_webui.personal_mcp import router as personal_mcp_router' not in main
        or not all((root / f).is_file() for f in files)):
        raise SystemExit('Incomplete or incompatible backend patch; stop and inspect the base image')
    legacy_hashes = {
        'personal_mcp.py': '2257f35c6883d3701c2b31e60b905aa82458d3c1b9b44b7353da6aa2dcb4fed8',
        'personal_mcp_store.py': 'd2e1c45de448eb64da347be405cef0308f4178e0582fc69451e5db31f7f17cd7',
        'personal_mcp.html': 'ddb116d2e093fbc7d336c19eda8e45d922f1b420f8333a335c27330fb9a8ec93',
    }
    v030_hashes = {
        'personal_mcp.py': 'a260f9e4129def78066973567a983267aae28ee0e2845d3a2bf4bb2f39f844d7',
        'personal_mcp_store.py': '534418879aa8ce07d17e3140dcb5d1d1388bcb587592750b7ce3a63ac6c55047',
        'personal_mcp.html': '17a7550c2b1f8e141d31d51b63d987a4713aafc8de94d81ed20dce8a1f7453bb',
    }
    v031_hashes = {
        **v030_hashes,
        'personal_mcp.py': '779ca0302f1f4a6869daf25d1887ea130d80663ad6d1dea2aa974ad9b5d6ced7',
    }
    if all((root / f).read_bytes() == (source / f).read_bytes() for f in files):
        print('Existing v0.3 backend verified; keeping it unchanged')
    elif all(hashlib.sha256((root / f).read_bytes()).hexdigest() == v031_hashes[f] for f in files):
        for f in files:
            shutil.copyfile(source / f, root / f)
        print('Existing v0.3.1 personal MCP page updated')
    elif all(hashlib.sha256((root / f).read_bytes()).hexdigest() == v030_hashes[f] for f in files):
        for f in files:
            shutil.copyfile(source / f, root / f)
        print('Existing v0.3.0 backend upgraded to v0.3.1')
    elif all(hashlib.sha256((root / f).read_bytes()).hexdigest() == legacy_hashes[f] for f in files):
        for f in files:
            shutil.copyfile(source / f, root / f)
        print('Existing v0.1/v0.2.1 backend upgraded to v0.3')
    else:
        raise SystemExit('Existing backend differs from known bundles; review before upgrading')
else:
    subprocess.run([sys.executable, str(source / 'patch.py'), str(root)], check=True)
    for f in files:
        shutil.copyfile(source / f, root / f)
for f in ('main.py', 'utils/tools.py', 'personal_mcp.py', 'personal_mcp_store.py'):
    p = root / f
    compile(p.read_text(), str(p), 'exec')
