"""Regression tests in a temporary project; never open the user's databases or keys."""
import importlib.util
import json
import re
from html.parser import HTMLParser
import os
from pathlib import Path
import shutil
import sys
import tempfile
import socket
import threading
from urllib.request import urlopen
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from werkzeug.datastructures import MultiDict
from jinja2 import nodes

ROOT = Path(__file__).resolve().parents[1]


class UnificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.work = Path(cls.temp.name)
        cls.previous_cwd = Path.cwd()
        for name in ['app.py', 'app_version.py', 'runtime_paths.py', 'localization.py', 'ui_preferences.py', 'yubikey_auth.py', 'security_logger.py', 'service_catalog.py', 'ai_services_schema.json']:
            shutil.copy2(ROOT / name, cls.work / name)
        for name in ['templates', 'static', 'translations']:
            shutil.copytree(ROOT / name, cls.work / name)
        cls.key = Fernet.generate_key().decode()
        (cls.work / '.env').write_text('SECRET_KEY=' + cls.key + '\n', encoding='utf-8')
        (cls.work / 'config.json').write_text(json.dumps({'app_info': {'version': 'test'}, 'active_data_file': 'data/test.enc'}), encoding='utf-8')
        (cls.work / 'yubikey_config.json').write_text('{"enabled": false, "keys": []}', encoding='utf-8')
        cls.env = patch.dict(os.environ, {'SECRET_KEY': cls.key, 'YUBIKEY_STATIC_PASSWORDS': '', 'YUBIKEY_STATIC_PASSWORD': ''})
        cls.env.start()
        os.chdir(cls.work)
        sys.path.insert(0, str(cls.work))
        spec = importlib.util.spec_from_file_location('unified_app', cls.work / 'app.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.module.app.config.update(TESTING=True, SECRET_KEY='test-session-key')
        cls.module.check_internet_connection = lambda *a, **kw: False

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls.previous_cwd)
        sys.path.remove(str(cls.work))
        cls.env.stop()
        # Windows cannot delete files that are still open: close the security log first.
        import logging
        security = logging.getLogger('security')
        for handler in security.handlers[:]:
            handler.close()
            security.removeHandler(handler)
        cls.temp.cleanup()

    def setUp(self):
        self.m = self.module
        self.m.fernet = Fernet(self.key.encode())
        self.m.SECRET_KEY = self.key
        os.environ['SECRET_KEY'] = self.key
        self.m.app.config['active_data_file'] = 'data/test.enc'
        self.m.yubikey_auth.enabled = False
        self.m.yubikey_auth.keys = []
        self.m.yubikey_auth.static_passwords = []
        (self.work / '.env').write_text('SECRET_KEY=' + self.key + '\n', encoding='utf-8')
        self.client = self.m.app.test_client()
        with self.m.app.test_request_context():
            self.m.save_ai_services([])

    def add(self):
        return self.client.post('/add', data=MultiDict([
            ('name', 'Test Service'), ('provider', 'Example'), ('service_type', 'Other'),
            ('username', 'main'), ('password', 'main-secret'), ('additional_info', 'login note'),
            ('notes', 'service note'), ('extra_username[]', 'second'), ('extra_password[]', 'second-secret'),
            ('extra_username[]', 'third'), ('extra_password[]', 'third-secret'),
        ]))

    def load(self):
        with self.m.app.test_request_context():
            return self.m.load_ai_services()

    def test_create_edit_and_render_accounts(self):
        self.assertEqual(self.add().status_code, 302)
        service = self.load()[0]
        self.assertEqual(service['credentials_list'][0]['password_decrypted'], 'second-secret')
        for path in ['/', '/add', f"/edit/{service['id']}", '/settings', '/help', '/about']:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        # Remove the first extra row and leave the remaining password unchanged.
        response = self.client.post(f"/edit/{service['id']}", data=MultiDict([
            ('name', 'Edited'), ('extra_index[]', '1'), ('extra_username[]', 'third-edited'),
            ('extra_password[]', ''), ('additional_info', 'kept note'),
        ]))
        self.assertEqual(response.status_code, 302)
        self.assertIn('highlight_id=', response.location)
        records = self.load()
        self.assertEqual(len(records[0]['credentials_list']), 1)
        self.assertEqual(records[0]['credentials_list'][0]['password_decrypted'], 'third-secret')
        self.assertEqual(records[0]['credentials']['password_decrypted'], 'main-secret')

    def test_saved_data_has_no_plaintext_credentials(self):
        self.add()
        self.load()
        payload = self.m.fernet.decrypt((self.work / 'data/test.enc').read_bytes()).decode()
        self.assertNotIn('_decrypted', payload)
        self.assertNotIn('second-secret', payload)

    def test_external_key_conversion(self):
        self.add()
        other = Fernet(Fernet.generate_key())
        converted = self.m.re_encrypt_service_data(self.load()[0], self.m.fernet, other)
        self.assertEqual(other.decrypt(converted['credentials_list'][0]['password'].encode()), b'second-secret')
        self.assertNotIn('password_decrypted', converted['credentials_list'][0])

    def test_key_rotation_preserves_all_accounts(self):
        self.add()
        new_key = Fernet.generate_key().decode()
        response = self.client.post('/settings/change-key', data={'new_key': new_key, 'confirm_key': new_key})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.m.SECRET_KEY, new_key)
        service = self.load()[0]
        self.assertEqual(service['credentials']['password_decrypted'], 'main-secret')
        self.assertEqual(service['credentials_list'][0]['password_decrypted'], 'second-secret')
        payload = self.m.fernet.decrypt(Path(self.m.get_active_data_path()).read_bytes()).decode()
        self.assertNotIn('_decrypted', payload)

    def test_settings_page_leads_to_yubikey_setup(self):
        auth = self.m.yubikey_auth
        auth.keys = [{'client_id': '1', 'secret_key': 'dGVzdC1zZWNyZXQ=', 'name': 'Test', 'created_at': '2026-01-01T00:00:00'}]
        auth.enabled = True
        for path in ('/settings', '/yubikey/setup'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith('/yubikey/login'))
        with self.client.session_transaction() as session:
            session['yubikey_authenticated'] = True
        self.client.get('/language/ru')
        page = self.client.get('/settings').get_data(as_text=True)
        self.assertIn('id="sign-in-settings"', page)
        self.assertIn('href="/yubikey/setup"', page)
        self.assertIn('Настроено ключей: 1', page)
        self.assertNotIn('dGVzdC1zZWNyZXQ=', page)
        self.assertIn('href="/settings"', self.client.get('/yubikey/setup').get_data(as_text=True))

    def test_settings_routes_are_distinct(self):
        endpoints = {'change_main_key': '/settings/change-key', 'verify_key_data': '/settings/verify-key-data', 'generate_new_key': '/settings/generate-key'}
        for rule in self.m.app.url_map.iter_rules():
            if rule.endpoint in endpoints:
                self.assertEqual(rule.rule, endpoints[rule.endpoint])
                self.assertIn('POST', rule.methods)
        self.assertEqual(self.client.post('/settings/generate-key').status_code, 200)

    def test_bulk_delete(self):
        self.add()
        self.assertEqual(self.client.post('/delete-all-services').status_code, 302)
        self.assertEqual(self.load(), [])

    def test_enrolled_key_management_requires_login(self):
        self.m.yubikey_auth.enabled = True
        self.m.yubikey_auth.keys = [{'name': 'test-key', 'client_id': '1', 'secret_key': 'test'}]
        for path in ['/yubikey/setup', '/yubikey/remove/0', '/delete-all-services']:
            response = self.client.post(path)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith('/yubikey/login'))

    def test_windows_data_path_is_portable(self):
        self.m.app.config['active_data_file'] = r'C:\old\project\data\test.enc'
        self.assertEqual(Path(self.m.get_active_data_path()).resolve(), (self.work / 'data/test.enc').resolve())

    def test_idle_connection_does_not_block_desktop_navigation(self):
        ready = threading.Event()
        accepted = threading.Event()
        servers = []
        original_factory = self.m.make_server

        def capture_server(*args, **kwargs):
            server = original_factory(*args, **kwargs)
            original_accept = server.get_request

            def accept():
                connection = original_accept()
                accepted.set()
                return connection

            server.get_request = accept
            servers.append(server)
            ready.set()
            return server

        idle = None
        with patch.object(self.m, 'make_server', side_effect=capture_server):
            worker = threading.Thread(target=self.m._start_flask_server, daemon=True)
            worker.start()
            try:
                self.assertTrue(ready.wait(5), 'Desktop server did not start')
                port = servers[0].server_port
                idle = socket.create_connection(('127.0.0.1', port), timeout=2)
                self.assertTrue(accepted.wait(2), 'Idle connection was not accepted')
                with urlopen(f'http://127.0.0.1:{port}/about', timeout=2) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn(b'AllManagerC', response.read())
            finally:
                if idle:
                    idle.close()
                if servers:
                    servers[0].shutdown()
                    servers[0].server_close()
                worker.join(timeout=5)

    def test_github_icon_is_used(self):
        response = self.client.get('/')
        self.assertIn(b'images/ALLc.png', response.data)
        self.assertIn(b'images/icon.ico', response.data)

    def test_interface_language_switch_is_persistent(self):
        for language, html_lang, marker in [('ru', 'ru', 'Настройки'), ('en', 'en', 'Settings'), ('zh', 'zh-Hans', '设置')]:
            response = self.client.get(f'/language/{language}?next=/')
            self.assertEqual(response.status_code, 302)
            page = self.client.get('/').data.decode('utf-8')
            self.assertIn(f'<html lang="{html_lang}"', page)
            self.assertIn(marker, page)
        self.assertEqual(self.client.get('/language/fr').status_code, 404)

    def test_ui_preferences_persist_in_profile_config(self):
        self.assertEqual(self.client.get('/language/zh?next=/').status_code, 302)
        zoom = self.client.post('/ui_preferences', json={'zoom': '70'})
        self.assertEqual(zoom.status_code, 200)
        self.assertTrue(zoom.get_json()['success'])
        config = json.loads((self.work / 'config.json').read_text(encoding='utf-8'))
        self.assertEqual(config['ui']['language'], 'zh')
        self.assertEqual(config['ui']['zoom'], '70')

        # Cookie-less client still restores language and zoom from the profile.
        fresh = self.m.app.test_client()
        page = fresh.get('/').data.decode('utf-8')
        self.assertIn('<html lang="zh-Hans"', page)
        self.assertIn('const serverZoom = "70"', page)
        self.assertEqual(fresh.post('/ui_preferences', json={'zoom': '33'}).status_code, 400)

    def test_fresh_session_defaults_to_english(self):
        config_path = self.work / 'config.json'
        config = json.loads(config_path.read_text(encoding='utf-8'))
        config.pop('ui', None)
        config_path.write_text(json.dumps(config), encoding='utf-8')
        fresh = self.m.app.test_client()
        page = fresh.get('/').data.decode('utf-8')
        self.assertIn('<html lang="en"', page)
        self.assertIn('Settings', page)

    def test_settings_help_about_catalogs_are_complete(self):
        for filename in ('layout.html', 'settings.html', 'help.html', 'about.html'):
            source = (ROOT / 'templates' / filename).read_text(encoding='utf-8')
            for call in self.m.app.jinja_env.parse(source).find_all(nodes.Call):
                if isinstance(call.node, nodes.Name) and call.node.name == '_':
                    key = call.args[0].value
                    for language in ('en', 'zh'):
                        with self.subTest(template=filename, language=language, key=key):
                            self.assertTrue(self.m.app.extensions['translations'][language].get(key))

    def test_settings_help_about_have_no_untranslated_ui(self):
        class VisibleText(HTMLParser):
            def __init__(self):
                super().__init__()
                self.skipped = 0
                self.strings = []

            def handle_starttag(self, tag, attrs):
                if tag in ('script', 'style'):
                    self.skipped += 1
                for key, value in attrs:
                    if key in ('title', 'placeholder', 'aria-label') and value:
                        self.strings.append(value)

            def handle_endtag(self, tag):
                if tag in ('script', 'style'):
                    self.skipped -= 1

            def handle_data(self, text):
                if not self.skipped and text.strip() != 'Русский':
                    self.strings.append(text)

        for language in ('en', 'zh'):
            self.client.get('/language/' + language)
            for path in ('/settings', '/help', '/about'):
                with self.subTest(language=language, path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    parser = VisibleText()
                    parser.feed(response.get_data(as_text=True))
                    untranslated = [text for text in parser.strings if re.search('[А-Яа-яЁё]', text)]
                    self.assertEqual(untranslated, [])

    def test_settings_validation_messages_follow_language(self):
        for language, expected in [('en', 'The keys do not match.'), ('zh', '两个密钥不一致。'), ('ru', 'Ошибка: ключи не совпадают.')]:
            self.client.get('/language/' + language)
            response = self.client.post('/settings/change-key', data={'new_key': 'a', 'confirm_key': 'b'}, follow_redirects=True)
            self.assertIn(expected, response.get_data(as_text=True))

    def test_localization_preserves_user_text(self):
        self.client.post('/add', data={'name': 'Мой сервис', 'notes': 'Справка — моя заметка'})
        for language in ('en', 'zh'):
            self.client.get('/language/' + language)
            page = self.client.get('/').get_data(as_text=True)
            self.assertIn('Мой сервис', page)
            self.assertIn('Справка — моя заметка', page)

    def test_language_redirect_rejects_external_target(self):
        response = self.client.get('/language/en?next=https://example.com')
        self.assertEqual(response.location, '/')

    def test_unified_multi_account_create_promote_and_clear_password(self):
        create_resp = self.client.post('/add', data=MultiDict([
            ('name', 'ChatGPT Plus'),
            ('provider', 'OpenAI'),
            ('service_type', 'AI Writing Assistant'),
            ('status', 'active'),
            ('gradient_color', '#10a37f'),
            ('account_form_mode', 'unified'),
            ('account_primary_index', '0'),
            ('account_source[]', 'new'),
            ('account_label[]', 'Personal'),
            ('account_login_method[]', 'google'),
            ('account_login_method_custom[]', ''),
            ('account_username[]', 'me@gmail.com'),
            ('account_password[]', 'google-backup-pw'),
            ('account_clear_password[]', '0'),
            ('account_additional_info[]', '2FA in Google Auth'),
            ('account_source[]', 'new'),
            ('account_label[]', 'Work'),
            ('account_login_method[]', 'password'),
            ('account_login_method_custom[]', ''),
            ('account_username[]', 'work@company.com'),
            ('account_password[]', 'work-secret-123'),
            ('account_clear_password[]', '0'),
            ('account_additional_info[]', 'Team workspace'),
            ('account_source[]', 'new'),
            ('account_label[]', 'Bot'),
            ('account_login_method[]', 'other'),
            ('account_login_method_custom[]', 'Telegram'),
            ('account_username[]', '@my_bot'),
            ('account_password[]', 'bot-token-xyz'),
            ('account_clear_password[]', '0'),
            ('account_additional_info[]', 'API note'),
        ]))
        self.assertEqual(create_resp.status_code, 302)
        service = self.load()[0]
        self.assertEqual(service['preferred_oauth_method'], 'google')
        self.assertEqual(service['credentials']['label'], 'Personal')
        self.assertEqual(service['credentials']['login_method'], 'google')
        self.assertEqual(service['credentials']['password_decrypted'], 'google-backup-pw')
        self.assertEqual(len(service['credentials_list']), 2)
        self.assertEqual(service['credentials_list'][0]['label'], 'Work')
        self.assertEqual(service['credentials_list'][0]['login_method'], 'password')
        self.assertEqual(service['credentials_list'][0]['password_decrypted'], 'work-secret-123')
        self.assertEqual(service['credentials_list'][1]['login_method'], 'other')
        self.assertEqual(service['credentials_list'][1]['login_method_custom'], 'Telegram')

        # Card and edit form render all accounts and login methods cleanly
        index_html = self.client.get('/').get_data(as_text=True)
        for marker in ('Personal', 'Work', 'Bot', 'Google', 'Telegram', 'me@gmail.com', 'work@company.com'):
            self.assertIn(marker, index_html)
        edit_html = self.client.get(f"/edit/{service['id']}").get_data(as_text=True)
        self.assertIn('account_form_mode', edit_html)
        self.assertIn('Telegram', edit_html)

        # Promote Work (extra:0) to Primary, leave passwords blank, and clear Personal's password
        edit_resp = self.client.post(f"/edit/{service['id']}", data=MultiDict([
            ('name', 'ChatGPT Plus'),
            ('provider', 'OpenAI'),
            ('service_type', 'AI Writing Assistant'),
            ('status', 'active'),
            ('gradient_color', '#10a37f'),
            ('account_form_mode', 'unified'),
            ('account_primary_index', '1'),
            ('account_source[]', 'primary'),
            ('account_label[]', 'Personal'),
            ('account_login_method[]', 'google'),
            ('account_login_method_custom[]', ''),
            ('account_username[]', 'me@gmail.com'),
            ('account_password[]', ''),
            ('account_clear_password[]', '1'),
            ('account_additional_info[]', '2FA in Google Auth'),
            ('account_source[]', 'extra:0'),
            ('account_label[]', 'Work'),
            ('account_login_method[]', 'password'),
            ('account_login_method_custom[]', ''),
            ('account_username[]', 'work@company.com'),
            ('account_password[]', ''),
            ('account_clear_password[]', '0'),
            ('account_additional_info[]', 'Team workspace updated'),
        ]))
        self.assertEqual(edit_resp.status_code, 302)
        updated = self.load()[0]
        self.assertEqual(updated['credentials']['label'], 'Work')
        self.assertEqual(updated['credentials']['username_decrypted'], 'work@company.com')
        self.assertEqual(updated['credentials']['password_decrypted'], 'work-secret-123')
        self.assertEqual(updated['credentials']['additional_info_decrypted'], 'Team workspace updated')
        self.assertEqual(updated['preferred_oauth_method'], '')
        self.assertEqual(len(updated['credentials_list']), 1)
        self.assertEqual(updated['credentials_list'][0]['label'], 'Personal')
        self.assertEqual(updated['credentials_list'][0]['password_decrypted'], '')

        # Ensure no plaintext secrets exist in the persisted encrypted vault
        payload = self.m.fernet.decrypt((self.work / 'data/test.enc').read_bytes()).decode()
        self.assertNotIn('work-secret-123', payload)
        self.assertNotIn('_decrypted', payload)

    def test_service_form_and_card_translations_are_complete(self):
        for filename in ('_service_form.html', 'edit_service.html', 'add_service.html', 'card_content.html', 'index.html'):
            source = (ROOT / 'templates' / filename).read_text(encoding='utf-8')
            for call in self.m.app.jinja_env.parse(source).find_all(nodes.Call):
                if isinstance(call.node, nodes.Name) and call.node.name == '_' and call.args:
                    if isinstance(call.args[0], nodes.Const):
                        key = call.args[0].value
                        for language in ('en', 'zh'):
                            with self.subTest(template=filename, language=language, key=key):
                                self.assertTrue(self.m.app.extensions['translations'][language].get(key))


    # --- list page, quick edits and secrets on demand

    def test_list_page_never_contains_passwords_or_login_notes(self):
        self.add()
        page = self.client.get('/').get_data(as_text=True)
        for secret in ('main-secret', 'second-secret', 'login note'):
            self.assertNotIn(secret, page)
        service_id = self.load()[0]['id']

        def reveal(account, field):
            return self.client.post(f'/service/{service_id}/secret', json={'account': account, 'field': field})

        self.assertEqual(reveal(0, 'password').get_json()['value'], 'main-secret')
        self.assertEqual(reveal(1, 'password').get_json()['value'], 'second-secret')
        self.assertEqual(reveal(0, 'additional_info').get_json()['value'], 'login note')
        for account, field in [(9, 'password'), (-1, 'password'), (True, 'password'), ('0', 'password'), (0, 'username')]:
            self.assertEqual(reveal(account, field).status_code, 404)

    def test_quick_update_of_status_and_date(self):
        self.add()
        service_id = self.load()[0]['id']
        url = f'/service/{service_id}/quick'
        self.assertEqual(self.client.post(url, json={'next_payment_date': '2020-01-01'}).get_json()['payment_state'], 'overdue')
        self.assertEqual(self.client.post(url, json={'status': 'cancelled'}).get_json()['payment_state'], '')
        for bad in ({'status': 'nope'}, {'next_payment_date': '0002-01-01'}, {'name': 'x'}, {}):
            self.assertEqual(self.client.post(url, json=bad).status_code, 400)
        service = self.load()[0]
        self.assertEqual((service['status'], service['subscription']['next_payment_date']), ('cancelled', '2020-01-01'))
        self.assertEqual(service['credentials']['password_decrypted'], 'main-secret')
        self.assertEqual(self.client.post(url, json={'next_payment_date': ''}).status_code, 200)
        self.assertEqual(self.client.post('/service/999/quick', json={'status': 'active'}).status_code, 404)

    def test_custom_type_and_features_reuse_known_spelling(self):
        self.client.post('/add', data={'name': 'A', 'service_type': '__custom__', 'service_type_custom': 'Переводчик', 'features': 'Chat'})
        self.client.post('/add', data={'name': 'B', 'service_type': '__custom__', 'service_type_custom': 'переводчик', 'features': 'chat, CHAT, api'})
        first, second = self.load()
        self.assertEqual((first['service_type'], second['service_type']), ('Переводчик', 'Переводчик'))
        self.assertEqual(second['features'], ['Chat', 'api'])
        self.assertIn('Переводчик', self.client.get('/add').get_data(as_text=True))

    def test_clear_removes_dashboard_and_billing_email(self):
        self.client.post('/add', data={'name': 'A', 'dashboard_url': 'https://dash.example/', 'account_email': 'bill@example.com'})
        page = self.client.get('/').get_data(as_text=True)
        self.assertIn('https://dash.example/', page)
        self.assertIn('bill@example.com', page)
        self.client.post(f"/clear/{self.load()[0]['id']}")
        self.assertNotIn('personal_cabinet', self.load()[0])

    def test_failed_save_reports_error_without_success(self):
        database = self.work / 'data/test.enc'
        good = database.read_bytes()
        database.write_bytes(b'broken')
        try:
            response = self.client.post('/add', data={'name': 'Lost'}, headers={'Accept': 'application/json'})
            self.assertEqual(response.status_code, 400)
            self.assertIn('decrypt', response.get_json()['error'])
            page = self.client.post('/add', data={'name': 'Lost'}, follow_redirects=True).get_data(as_text=True)
            self.assertNotIn('successfully', page)
        finally:
            database.write_bytes(good)

    def test_invalid_form_is_rejected(self):
        for data in ({'name': ' '}, {'name': 'A', 'cost_monthly': 'abc'}, {'name': 'A', 'cost_monthly': 'nan'},
                     {'name': 'A', 'cost_monthly': '-1'}, {'name': 'A', 'next_payment_date': '31.12.2026'}):
            response = self.client.post('/add', data=data, headers={'Accept': 'application/json'})
            self.assertEqual(response.status_code, 400, data)
        self.assertEqual(self.load(), [])

    # --- sign-in and requests from other sites

    def protect(self):
        self.m.yubikey_auth.enabled = True
        self.m.yubikey_auth.keys = [{'name': 'test-key', 'client_id': '1', 'secret_key': 'test'}]
        self.m.yubikey_auth._reset_pin_failures()

    def set_security(self, security):
        path = self.work / 'config.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        config['security'] = security
        path.write_text(json.dumps(config), encoding='utf-8')

    def test_default_pin_does_not_open_the_app(self):
        self.protect()
        for security in ({}, {'dev_pin': '1234'}, {'secret_pin': {'current_pin': '1234'}}):
            self.set_security(security)
            self.assertFalse(self.client.post('/secret/login', data={'pin': '1234'}).get_json()['success'])
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.post('/dev_login', json={'pin': '1234'}).status_code, 302)

    def test_own_pin_works_and_is_stored_hashed(self):
        self.protect()
        self.set_security({'secret_pin': {'current_pin': '4321'}})
        self.assertTrue(self.client.post('/secret/login', data={'pin': '4321'}).get_json()['success'])
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertNotIn('4321', (self.work / 'config.json').read_text(encoding='utf-8'))

        def change(old, new):
            return self.client.post('/secret/change_pin', data={'old_pin': old, 'new_pin1': new, 'new_pin2': new}).get_json()['success']

        self.assertFalse(change('4321', '12345'))
        self.assertTrue(change('4321', '987654'))
        fresh = self.m.app.test_client()
        self.assertFalse(fresh.post('/secret/login', data={'pin': '4321'}).get_json()['success'])
        self.assertTrue(fresh.post('/secret/login', data={'pin': '987654'}).get_json()['success'])

    def test_sign_in_form_shows_the_pin_length_only(self):
        auth = self.m.yubikey_auth
        self.client.get('/language/ru')
        page = lambda: self.client.get('/help').get_data(as_text=True)
        self.set_security({})
        self.assertNotIn('secretPinHint', page())
        self.set_security({'secret_pin': {'current_pin': '80417526'}})
        self.assertEqual(auth.secret_pin_length(), 8)
        self.assertIn('id="secretPinHint"', page())
        self.assertNotIn('80417526', page())
        auth._store_secret_pin('9152637')
        self.assertEqual(auth.secret_pin_length(), 7)
        self.set_security({'secret_pin': {'pin_hash': 'old-profile'}})
        self.assertEqual(auth.secret_pin_length(), 0)
        with patch.dict(os.environ, {'DEV_PIN': '804175'}):
            self.assertEqual(auth.secret_pin_length(), 6)

    def test_pin_cannot_be_guessed_through_the_change_form(self):
        self.protect()
        self.set_security({'secret_pin': {'current_pin': '4321'}})
        change = {'old_pin': '4321', 'new_pin1': '987654', 'new_pin2': '987654'}
        self.assertEqual(self.client.post('/secret/change_pin', data=change).status_code, 401)
        self.client.post('/secret/login', data={'pin': '4321'})
        for _attempt in range(3):
            self.client.post('/secret/change_pin', data={**change, 'old_pin': '0000'})
        self.assertFalse(self.client.post('/secret/change_pin', data=change).get_json()['success'])
        self.assertEqual(self.client.post('/secret/login', data={'pin': '4321'}).status_code, 429)
        self.m.yubikey_auth._reset_pin_failures()

    def test_other_sites_cannot_drive_the_local_server(self):
        self.add()
        foreign = {'Origin': 'https://evil.example'}
        self.assertEqual(self.client.post('/delete-all-services', headers=foreign).status_code, 403)
        self.assertEqual(self.client.get('/shutdown', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.client.get('/', headers={'Host': 'evil.example'}).status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', self.client.get('/', headers=foreign).headers)
        self.assertEqual(self.client.post('/settings/generate-key', headers={'Origin': 'http://localhost'}).status_code, 200)
        self.assertEqual(len(self.load()), 1)


if __name__ == '__main__':
    unittest.main()
