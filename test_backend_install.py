import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).parent
FILES = ('personal_mcp.py', 'personal_mcp_store.py', 'personal_mcp.html')

class BackendInstallTest(unittest.TestCase):
    def test_clean_and_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'utils/mcp').mkdir(parents=True)
            (root / 'utils/tools.py').write_text('async def build_tool_server_headers(connection, request, user):\n    headers, cookies = {}, {}\n    return headers, cookies\nasync def connect_mcp_server():\n    await build_tool_server_headers(None, None, None)\n')
            (root / 'main.py').write_text('app.include_router(tools.router, prefix="/api/v1/tools")\n')
            (root / 'utils/middleware.py').write_text('async def test():\n    await connect_mcp_server()\n')
            (root / 'utils/mcp/client.py').write_text('# httpx2 streamable_http_client same-origin\n')
            cmd = [sys.executable, str(HERE/'install_backend.py'), str(root)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            before = {f: (root / f).read_bytes() for f in (*FILES, 'main.py', 'utils/tools.py')}
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('keeping it unchanged', result.stdout)
            for f, content in before.items():
                self.assertEqual((root / f).read_bytes(), content)
            (root/'personal_mcp.html').write_text('modified')
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((root/'personal_mcp.html').read_text(), 'modified')
            (root/'personal_mcp.html').unlink()
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

if __name__ == '__main__': unittest.main()
