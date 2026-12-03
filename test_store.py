import tempfile
import unittest
from pathlib import Path
from cryptography.fernet import Fernet
from personal_mcp_store import Store, fingerprint

class StoreTest(unittest.TestCase):
    def test_isolation_and_encryption(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.sqlite'
            k=Fernet.generate_key()
            a=Store(p,k)
            a.put('alice','redmine','f1','alice-private-key-123456')
            a.put('bob','redmine','f1','bob-private-key-123456')
            self.assertEqual(a.get('alice','redmine','f1'),'alice-private-key-123456')
            self.assertEqual(a.get('bob','redmine','f1'),'bob-private-key-123456')
            self.assertIsNone(a.get('alice','gitlab','f1'))
            self.assertIsNone(a.get('alice','redmine','f2'))
            self.assertNotIn(b'alice-private-key-123456',p.read_bytes())
            self.assertNotIn(b'bob-private-key-123456',p.read_bytes())
            with self.assertRaises(ValueError): Store(p,Fernet.generate_key()).get('alice','redmine','f1')
            a.delete('alice','redmine')
            self.assertIsNone(a.get('alice','redmine','f1'))
            self.assertEqual(a.get('bob','redmine','f1'),'bob-private-key-123456')
    def test_endpoint_change(self):
        c={'info':{'id':'redmine'},'url':'https://example.org/mcp','headers':{'X-Key':'${MCP_USER_KEY}'}}
        a=fingerprint(c)
        c['url']='https://other.example.org/mcp'
        self.assertNotEqual(a,fingerprint(c))
        c['url']='https://example.org/mcp'
        c['headers']={'Authorization':'Bearer ${MCP_USER_KEY}'}
        self.assertNotEqual(a,fingerprint(c))

if __name__=='__main__': unittest.main()
