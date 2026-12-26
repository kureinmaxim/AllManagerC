"""Data-safety regressions: wrong key, damaged file, parallel saves, session secret.

Every case runs in a temporary project in its own process, because app.py reads
.env and config.json at import time. Real user data is never opened.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
FILES = ['app.py', 'app_version.py', 'runtime_paths.py', 'localization.py', 'ui_preferences.py',
         'yubikey_auth.py', 'security_logger.py', 'service_catalog.py', 'ai_services_schema.json']
DIRS = ['templates', 'static', 'translations']

PRELUDE = textwrap.dedent('''
    import sys, os, json, importlib.util, io, contextlib, threading
    from pathlib import Path
    sys.path.insert(0, os.getcwd())
    with contextlib.redirect_stdout(io.StringIO()):
        spec = importlib.util.spec_from_file_location('app_under_test', 'app.py')
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.app.config['TESTING'] = True
    m.check_internet_connection = lambda *a, **k: False
    c = m.app.test_client()
    def services():
        with m.app.test_request_context(), contextlib.redirect_stdout(io.StringIO()):
            return m.load_ai_services()
    def add(name):
        with contextlib.redirect_stdout(io.StringIO()):
            return c.post('/add', data={'name': name, 'provider': 'X', 'service_type': 'Other',
                                         'username': 'u', 'password': 'p'})
    def out(**kw): print('RESULT ' + json.dumps(kw))
''')


class DataSafetyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.work = Path(self._tmp.name)
        for name in FILES:
            shutil.copy2(ROOT / name, self.work / name)
        for name in DIRS:
            shutil.copytree(ROOT / name, self.work / name)
        (self.work / 'yubikey_config.json').write_text('{"enabled": false, "keys": []}', encoding='utf-8')

    def tearDown(self):
        self._tmp.cleanup()

    def run_app(self, body):
        env = {k: v for k, v in os.environ.items()
               if k not in {'SECRET_KEY', 'FLASK_SECRET_KEY', 'DEV_PIN', 'DEVELOPER_PIN'}
               and not k.startswith('YUBIKEY')}
        env['PYTHONIOENCODING'] = 'utf-8'
        result = subprocess.run([sys.executable, '-c', PRELUDE + textwrap.dedent(body)], cwd=self.work,
                                env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        lines = [l[7:] for l in result.stdout.splitlines() if l.startswith('RESULT ')]
        return json.loads(lines[-1]) if lines else {}

    def data_file(self):
        return next((self.work / 'data').glob('*.enc'))

    def test_wrong_key_does_not_overwrite_database(self):
        self.run_app("add('one'); add('two')")
        original_env = (self.work / '.env').read_text(encoding='utf-8')
        before = self.data_file().read_bytes()
        (self.work / '.env').write_text('SECRET_KEY=' + Fernet.generate_key().decode() + '\n', encoding='utf-8')
        self.run_app("add('written with another key')")
        self.assertEqual(self.data_file().read_bytes(), before)
        (self.work / '.env').write_text(original_env, encoding='utf-8')
        self.assertEqual(self.run_app("out(n=len(services()))"), {'n': 2})

    def test_damaged_database_is_left_untouched(self):
        self.run_app("add('one')")
        damaged = self.data_file().read_bytes()[:40]
        self.data_file().write_bytes(damaged)
        self.run_app("add('two')")
        self.assertEqual(self.data_file().read_bytes(), damaged)

    def test_save_keeps_previous_version_as_backup(self):
        self.run_app("add('one'); add('two')")
        backup = Path(str(self.data_file()) + '.bak')
        self.assertTrue(backup.is_file())
        self.assertFalse(list((self.work / 'data').glob('*.tmp-*')))

    def test_parallel_requests_keep_every_service(self):
        result = self.run_app('''
            import urllib.request, urllib.parse
            from werkzeug.serving import make_server
            srv = make_server('127.0.0.1', 0, m.app, threaded=True)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = 'http://127.0.0.1:%d/add' % srv.server_port
            def post(i):
                body = urllib.parse.urlencode({'name': 'S%d' % i, 'provider': 'X', 'service_type': 'Other'}).encode()
                urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60).read()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                for i in range(5):
                    post(i)
                threads = [threading.Thread(target=post, args=(i,)) for i in range(5, 25)]
                [t.start() for t in threads]; [t.join() for t in threads]
            s = services()
            out(n=len(s), ids=len({x['id'] for x in s}))
            srv.shutdown()
        ''')
        self.assertEqual(result, {'n': 25, 'ids': 25})

    def test_session_secret_is_random_and_persistent(self):
        first = self.run_app("out(key=m.app.config['SECRET_KEY'])")['key']
        second = self.run_app("out(key=m.app.config['SECRET_KEY'])")['key']
        self.assertNotIn(first, {'a-default-secret-key-for-flash', 'portable_app_key'})
        self.assertGreaterEqual(len(first), 32)
        self.assertEqual(first, second)

    def test_forged_cookie_with_old_default_secret_is_rejected(self):
        result = self.run_app('''
            from flask import Flask
            from flask.sessions import SecureCookieSessionInterface
            fake = Flask('forger'); fake.secret_key = 'a-default-secret-key-for-flash'
            cookie = SecureCookieSessionInterface().get_signing_serializer(fake).dumps({'yubikey_authenticated': True})
            m.yubikey_auth.enabled = True
            m.yubikey_auth.keys = [{'public_id': 'cccccccccccc', 'name': 'k'}]
            c.set_cookie('allmanagerc_session', cookie)
            r = c.get('/')
            out(status=r.status_code, location=r.headers.get('Location'))
        ''')
        self.assertEqual(result, {'status': 302, 'location': '/yubikey/login'})


if __name__ == '__main__':
    unittest.main()
