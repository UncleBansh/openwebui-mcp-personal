"""Unit tests plus HTTP integration against a stub upstream MCP integration."""
import asyncio
import importlib
import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from personal_mcp_store import (Store, LEGACY, fingerprint, legacy_fingerprint,
                                render_headers, variable_headers)


def connection(headers, endpoint='https://example.org/mcp', sid='redmine'):
    return {'info': {'id': sid, 'name': 'Redmine'}, 'url': endpoint, 'headers': headers,
            'config': {'enable': True}, 'type': 'mcp', 'auth_type': 'none'}


class MultiTest(unittest.TestCase):
    def test_legacy_database_and_independent_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'old.sqlite'
            key = Fernet.generate_key()
            old = connection({'X-Redmine-API-Key': '${MCP_USER_KEY}'})
            oldfp = fingerprint(old)
            # Create original v0.1 schema and ciphertext directly.
            with sqlite3.connect(p) as db:
                db.execute('CREATE TABLE credentials (user_id TEXT NOT NULL, server_id TEXT NOT NULL, fingerprint TEXT NOT NULL, ciphertext BLOB NOT NULL, PRIMARY KEY(user_id, server_id))')
                for user, secret in [('alice', 'alice-old-secret'), ('bob', 'bob-old-secret')]:
                    db.execute('INSERT INTO credentials VALUES (?,?,?,?)', (user,'redmine',oldfp,Fernet(key).encrypt(json.dumps([user,'redmine',oldfp,secret]).encode())))
            s = Store(p,key)
            self.assertEqual(s.get_values('alice','redmine',oldfp,(LEGACY,),oldfp), {LEGACY:'alice-old-secret'})
            new = connection({**old['headers'], 'Authorization':'Bearer ${MCP_USER_AUTH_TOKEN}', 'X-Other':'${MCP_USER_AUTH_TOKEN}', 'X-App':'static'})
            fp, names, lfp = fingerprint(new), tuple(variable_headers(new)), legacy_fingerprint(new)
            self.assertEqual(lfp,oldfp)
            self.assertEqual(s.get_values('alice','redmine',fp,names,lfp),{LEGACY:'alice-old-secret'})
            with self.assertRaises(ValueError): render_headers(new,{LEGACY:'alice-old-secret'})
            self.assertEqual(s.save_values('alice','redmine',fp,names,lfp,{'MCP_USER_AUTH_TOKEN':'alice-auth-secret'}),set(names))
            self.assertEqual(render_headers(new,s.get_values('alice','redmine',fp,names,lfp)),{'X-Redmine-API-Key':'alice-old-secret','Authorization':'Bearer alice-auth-secret','X-Other':'alice-auth-secret'})
            self.assertEqual(s.get_values('bob','redmine',fp,names,lfp),{LEGACY:'bob-old-secret'})
            s.save_values('alice','redmine',fp,names,lfp,{LEGACY:'alice-replacement'})
            self.assertEqual(s.get_values('alice','redmine',fp,names,lfp)['MCP_USER_AUTH_TOKEN'],'alice-auth-secret')
            self.assertIsNone(s.get('alice','redmine',oldfp))
            changed=connection(new['headers'],'https://another.example.org/mcp')
            self.assertEqual(s.get_values('alice','redmine',fingerprint(changed),names,legacy_fingerprint(changed)),{})
            self.assertEqual(s.get_values('alice','gitlab',fp,names,lfp),{})
            self.assertNotIn(b'alice-auth-secret',p.read_bytes())
            self.assertNotIn(b'alice-replacement',p.read_bytes())
            with self.assertRaises(ValueError): Store(p,Fernet.generate_key()).get_values('alice','redmine',fp,names,lfp)
            s.delete('alice','redmine')
            self.assertEqual(s.get_values('alice','redmine',fp,names,lfp),{})
            self.assertEqual(s.get('bob','redmine',oldfp),'bob-old-secret')

    def test_legacy_single_updates_remain_rollback_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'db',Fernet.generate_key())
            c=connection({'Authorization':'Bearer ${MCP_USER_KEY}'})
            fp=fingerprint(c)
            s.save_values('alice','redmine',fp,(LEGACY,),legacy_fingerprint(c),{LEGACY:'legacy-token'})
            self.assertEqual(s.get('alice','redmine',fp),'legacy-token')
            self.assertEqual(s.get_values('alice','redmine',fp,(LEGACY,),fp),{LEGACY:'legacy-token'})

    def test_templates_and_invalid_syntax(self):
        c=connection({'X-Token':'prefix ${MCP_USER_ID}:${MCP_USER_SECRET}', 'X-Id':'${MCP_USER_ID}', 'X-Static':'constant'})
        self.assertEqual(variable_headers(c),{'MCP_USER_ID':['X-Token','X-Id'],'MCP_USER_SECRET':['X-Token']})
        # A value with placeholder characters is never recursively expanded.
        self.assertEqual(render_headers(c,{'MCP_USER_ID':'${MCP_USER_SECRET}','MCP_USER_SECRET':'s'})['X-Token'],'prefix ${MCP_USER_SECRET}:s')
        for template in ['${MCP_USER_lower}', '${MCP_USER_KEY', '${MCP_USER_}', '${MCP_USER_KEY} ${MCP_USER_bad}']:
            with self.assertRaises(ValueError): variable_headers(connection({'X-Key':template}))
        with self.assertRaises(ValueError): render_headers(c,{'MCP_USER_ID':'bad\n','MCP_USER_SECRET':'s'})
        self.assertIsNone(legacy_fingerprint(connection({'X-Token':'${MCP_USER_KEY}:${MCP_USER_SECRET}'})))


class ApiTest(unittest.TestCase):
    def test_user_api_and_hook(self):
        c = connection({'X-Redmine-API-Key':'${MCP_USER_REDMINE_KEY}', 'Authorization':'Bearer ${MCP_USER_AUTH_TOKEN}', 'X-App':'static'})
        connections = [c, connection({'X-Key':'${MCP_USER_KEY}'}, sid='denied')]
        calls=[]
        class Config:
            @staticmethod
            async def get(*args): return connections
        async def access(user, conn): return conn['info']['id'] != 'denied'
        async def verified(request: Request):
            from fastapi import HTTPException
            token = request.headers.get('authorization','').removeprefix('Bearer ')
            if token not in ('alice','bob'): raise HTTPException(401)
            return types.SimpleNamespace(id=token)
        async def connect(request, sid, user, metadata):
            headers = {'authorization':'old','X-App':'static'}
            await backend.resolve_personal_headers(c,request,user,headers)
            calls.append(headers)
            class Client:
                async def disconnect(self): pass
            return Client(), ['a','b']
        modules={}
        def module(name, **attrs):
            m=types.ModuleType(name);m.__dict__.update(attrs);modules[name]=m
        for name in ('open_webui','open_webui.models','open_webui.utils'):
            module(name,__path__=[])
        module('open_webui.env', ENABLE_TOOL_SERVERS=True,AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL=True)
        module('open_webui.models.config',Config=Config)
        module('open_webui.utils.access_control',has_connection_access=access)
        module('open_webui.utils.auth',get_verified_user=verified)
        module('open_webui.utils.tools',connect_mcp_server=connect)
        modules['open_webui.personal_mcp_store']=sys.modules['personal_mcp_store']
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules,modules), patch.dict(os.environ, {'MCP_CREDENTIALS_DB':str(Path(tmp)/'db'),'MCP_CREDENTIALS_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
            spec=importlib.util.spec_from_file_location('test_personal_mcp_backend',Path(__file__).with_name('personal_mcp.py'))
            backend=importlib.util.module_from_spec(spec);spec.loader.exec_module(backend)
            app=FastAPI();app.include_router(backend.router,prefix='/api/v1/mcp-credentials')
            with TestClient(app) as client:
                base='/api/v1/mcp-credentials/servers'; alice={'Authorization':'Bearer alice'};bob={'Authorization':'Bearer bob'}
                self.assertEqual(client.get(base).status_code,401)
                rows=client.get(base,headers=alice).json();self.assertEqual(len(rows),1)
                fp=rows[0]['fingerprint'];self.assertFalse(rows[0]['configured'])
                def put(values,headers=alice,fingerprint=fp): return client.put(base+'/redmine',headers=headers,json={'values':values,'fingerprint':fingerprint})
                self.assertEqual(put({'MCP_USER_UNKNOWN':'private-unknown'}).status_code,400)
                invalid=put({'MCP_USER_REDMINE_KEY':['private-invalid']});self.assertEqual(invalid.status_code,400);self.assertNotIn('private-invalid',invalid.text)
                self.assertEqual(put({'MCP_USER_REDMINE_KEY':'bad\r\nHeader: yes'}).status_code,400)
                self.assertEqual(put({'MCP_USER_REDMINE_KEY':'secret-redmine'},fingerprint='bad').status_code,409)
                partial=put({'MCP_USER_REDMINE_KEY':'secret-redmine'});self.assertEqual(partial.status_code,200);self.assertFalse(partial.json()['configured']);self.assertNotIn('secret-redmine',partial.text)
                self.assertEqual(client.post(base+'/redmine/test',headers=alice).status_code,428);self.assertEqual(calls,[])
                saved=put({'MCP_USER_AUTH_TOKEN':'secret-auth'});self.assertEqual(saved.status_code,200);self.assertTrue(saved.json()['configured'])
                self.assertNotIn('secret-auth',client.get(base,headers=alice).text)
                self.assertFalse(client.get(base,headers=bob).json()[0]['configured'])
                self.assertEqual(client.post(base+'/redmine/test',headers=alice).json(),{'ok':True,'tools':2})
                self.assertEqual(calls[-1],{'X-Redmine-API-Key':'secret-redmine','Authorization':'Bearer secret-auth','X-App':'static'})
                self.assertEqual(client.post(base+'/redmine/test',headers=bob).status_code,428)
                self.assertEqual(client.put(base+'/denied',headers=alice,json={'values':{'MCP_USER_KEY':'x'},'fingerprint':'bad'}).status_code,404)
                self.assertTrue(put({'MCP_USER_AUTH_TOKEN':'bob-auth','MCP_USER_REDMINE_KEY':'bob-redmine'},headers=bob).json()['configured'])
                self.assertEqual(client.delete(base+'/redmine',headers=alice).status_code,200)
                self.assertFalse(client.get(base,headers=alice).json()[0]['configured'])
                self.assertTrue(client.get(base,headers=bob).json()[0]['configured'])
                self.assertEqual(client.post(base+'/redmine/test',headers=bob).status_code,200)
                self.assertEqual(calls[-1]['Authorization'],'Bearer bob-auth')
                # HTTP is opt-in and must match host AND effective port.
                c['url'] = 'http://192.0.2.132:4000/mcp/gitlab'
                with patch.dict(os.environ, {'MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS': ''}):
                    self.assertEqual(client.get(base,headers=alice).json(),[])
                    self.assertEqual(client.post(base+'/redmine/test',headers=alice).status_code,409)
                with patch.dict(os.environ, {'MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS': ' 192.0.2.132:4000, LITELLM:4000, redmine.test, [::1]:8080 '}):
                    rows = client.get(base,headers=alice).json()
                    self.assertEqual(len(rows),1)
                    self.assertFalse(rows[0]['configured'])
                    newfp=rows[0]['fingerprint']
                    self.assertTrue(put({'MCP_USER_AUTH_TOKEN':'http-auth','MCP_USER_REDMINE_KEY':'http-redmine'},fingerprint=newfp).json()['configured'])
                    self.assertEqual(client.post(base+'/redmine/test',headers=alice).status_code,200)
                    self.assertEqual(calls[-1]['Authorization'],'Bearer http-auth')
                    for endpoint in ('http://litellm:4000/mcp','http://redmine.test/mcp','http://redmine.test:80/mcp','http://[::1]:8080/mcp','https://example.org/mcp'):
                        self.assertEqual(backend.validate(connection({'X-Key':'${MCP_USER_KEY}'},endpoint)),'redmine')
                    for endpoint in ('http://192.0.2.132:4001/mcp','http://192.0.2.132/mcp','http://litellm.example.org:4000/mcp','http://redmine.test:81/mcp','http://user@litellm:4000/mcp','http://litellm:bad/mcp','http://litellm:4000/mcp#fragment','ftp://litellm:4000/mcp'):
                        with self.assertRaises(backend.HTTPException) as err:
                            backend.validate(connection({'X-Key':'${MCP_USER_KEY}'},endpoint))
                        self.assertEqual(err.exception.status_code,409)
                    with patch.object(backend,'AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL',False):
                        self.assertEqual(backend.validate(c),'redmine')
                        with self.assertRaises(backend.HTTPException) as err:
                            backend.validate(connection({'X-Key':'${MCP_USER_KEY}'}))
                        self.assertEqual(err.exception.status_code,503)
                for invalid in ('*','http://litellm:4000','litellm:abc','litellm:0','litellm:4000/path','user@litellm','litellm:65536'):
                    with patch.dict(os.environ, {'MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS':invalid}):
                        with self.assertRaises(backend.HTTPException) as err:
                            backend.validate(c)
                        self.assertEqual(err.exception.status_code,503)
                with patch.dict(os.environ, {'MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS':''}):
                    self.assertEqual(client.get(base,headers=alice).json(),[])
                    self.assertEqual(client.post(base+'/redmine/test',headers=alice).status_code,409)


if __name__=='__main__': unittest.main()
