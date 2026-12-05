import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from security import allowed_origins

ROOT = Path(__file__).resolve().parents[1]
TEST_SECRET = 'ci-only-session-key-not-for-deployment'
TEST_DB_PASSWORD = 'ci-only-postgres-password'


class RuntimeSecurityTest(unittest.TestCase):
    def import_app(self, **overrides):
        isolated_settings = {
            'BOARD_LOCAL_HTTP', 'CORS_ORIGIN', 'DATABASE_URL', 'DB_PASSWORD',
            'PAYJP_PUBLIC_KEY', 'PAYJP_SECRET_KEY', 'TRUSTED_PROXY_HOPS',
        }
        env = {key: value for key, value in os.environ.items() if key not in isolated_settings}
        env.update(BOARD_SECRET_KEY=TEST_SECRET, PYTHON_DOTENV_DISABLED='1', **overrides)
        return subprocess.run(
            [sys.executable, '-c', '''
import json
from app import app, init_db
with app.app_context():
    init_db()
response = app.test_client().get('/api/auth/session', base_url='https://board.example')
print(json.dumps({'debug': app.debug, 'cookie': response.headers['Set-Cookie']}))
'''],
            cwd=ROOT / 'backend', env=env, capture_output=True, text=True, timeout=30,
        )

    def test_flask_cors_is_absent(self):
        with self.assertRaises(importlib.metadata.PackageNotFoundError):
            importlib.metadata.version('Flask-Cors')

    def test_origin_policy_rejects_unsafe_configuration(self):
        self.assertEqual(allowed_origins('', secure_cookies=True), set())
        self.assertEqual(
            allowed_origins('https://board.example, https://other.example:8443', secure_cookies=True),
            {'https://board.example', 'https://other.example:8443'},
        )
        for origin in ('*', 'https://*.example', 'null', 'https://board.example/path',
                       'http://board.example', 'http://localhost:8080'):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                allowed_origins(origin, secure_cookies=True)

    def test_debug_stays_disabled_and_cookie_is_secure_by_default(self):
        result = self.import_app(DATABASE_URL='sqlite://', FLASK_DEBUG='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        settings = json.loads(result.stdout)
        self.assertFalse(settings['debug'])
        for attribute in ('Secure', 'HttpOnly', 'SameSite=Lax'):
            self.assertIn(attribute, settings['cookie'].split('; '))

    def test_builtin_db_configuration_requires_a_strong_password(self):
        for settings in ({}, {'DB_PASSWORD': 'postgres'}):
            with self.subTest(settings=settings):
                result = self.import_app(**settings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('DB_PASSWORD', result.stderr)


@unittest.skipUnless(os.getenv('BOARD_TEST_COMPOSE') == '1', 'set BOARD_TEST_COMPOSE=1 to test Docker Compose')
class ComposeSecurityTest(unittest.TestCase):
    def render_compose(self, **overrides):
        compose_variables = {
            'BOARD_LOCAL_HTTP', 'BOARD_SECRET_KEY', 'CORS_ORIGIN', 'DB_NAME', 'DB_PASSWORD',
            'DB_USER', 'PAYJP_PUBLIC_KEY', 'PAYJP_SECRET_KEY',
        }
        env = {
            key: value for key, value in os.environ.items()
            if key not in compose_variables and not key.startswith('COMPOSE_')
        }
        env.update(overrides)
        with tempfile.TemporaryDirectory() as directory:
            empty_env = Path(directory) / 'empty.env'
            empty_env.touch()
            return subprocess.run(
                ['docker', 'compose', '--env-file', str(empty_env), '-f', 'docker-compose.yml',
                 'config', '--format', 'json'],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
            )

    def test_missing_database_password_and_session_key_fail_configuration(self):
        for settings, variable in (
            ({'BOARD_SECRET_KEY': TEST_SECRET}, 'DB_PASSWORD'),
            ({'DB_PASSWORD': TEST_DB_PASSWORD}, 'BOARD_SECRET_KEY'),
        ):
            with self.subTest(variable=variable):
                result = self.render_compose(**settings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(variable, result.stderr)

    def test_database_is_private_and_local_ports_are_loopback_only(self):
        result = self.render_compose(DB_PASSWORD=TEST_DB_PASSWORD, BOARD_SECRET_KEY=TEST_SECRET)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(result.stdout)
        services = config['services']
        database = services['db']
        self.assertFalse(database.get('ports'))
        self.assertNotEqual(database.get('network_mode'), 'host')
        self.assertEqual(set(database['networks']), {'database'})
        self.assertTrue(config['networks']['database']['internal'])
        self.assertIn('database', services['backend']['networks'])
        self.assertNotIn('database', services['frontend']['networks'])
        for name in ('frontend', 'backend'):
            self.assertNotEqual(services[name].get('network_mode'), 'host')
            for port in services[name].get('ports', []):
                self.assertIn(port['host_ip'], {'127.0.0.1', '::1'})

    def test_backend_security_logs_have_rotation(self):
        result = self.render_compose(DB_PASSWORD=TEST_DB_PASSWORD, BOARD_SECRET_KEY=TEST_SECRET)
        self.assertEqual(result.returncode, 0, result.stderr)
        logging = json.loads(result.stdout)['services']['backend']['logging']
        self.assertEqual(logging['driver'], 'local')
        self.assertTrue({'max-size', 'max-file'} <= logging['options'].keys())
