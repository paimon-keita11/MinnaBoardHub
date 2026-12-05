import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from sqlalchemy import text

# Run local tests in memory and CI against a disposable PostgreSQL database.
database_url = os.getenv('TEST_DATABASE_URL', 'sqlite://')
if database_url != 'sqlite://' and not database_url.endswith('/minnaboard_test'):
    raise RuntimeError('TEST_DATABASE_URL must point to the disposable minnaboard_test database')
with patch.dict(os.environ, {
    'BOARD_SECRET_KEY': 'test-only-not-a-deployment-key-38-characters',
    'DATABASE_URL': database_url,
    'BOARD_LOCAL_HTTP': '1',
    'CORS_ORIGIN': 'http://localhost:8080',
    'PAYJP_PUBLIC_KEY': 'pk_test_mock',
    'PAYJP_SECRET_KEY': 'sk_test_mock',
    'TRUSTED_PROXY_HOPS': '0',
}):
    from app import Thread, app, db, init_db

ORIGIN = 'http://localhost:8080'


class BoardApiTest(unittest.TestCase):
    def setUp(self):
        with app.app_context():
            init_db()
        self.addCleanup(self.drop_database)
        self.client = app.test_client()

    @staticmethod
    def drop_database():
        with app.app_context():
            db.drop_all()

    def csrf(self, client=None):
        caller = client or self.client
        return {'X-CSRF-Token': caller.get('/api/auth/session').json['csrf_token']}

    def register(self, username='alice', client=None):
        caller = client or self.client
        response = caller.post('/api/auth/register', headers=self.csrf(caller), json={
            'username': username, 'password': 'a test password!',
        })
        self.assertEqual(response.status_code, 201)
        return {'X-CSRF-Token': response.json['csrf_token']}

    def test_authenticated_posting_and_legacy_attribution(self):
        with app.app_context():
            db.session.add(Thread(title='既存', content='投稿', author='alice'))
            db.session.commit()
        threads = self.client.get('/api/threads').json
        self.assertFalse(threads[0]['author_verified'])
        self.assertEqual(self.client.post('/api/threads', headers=self.csrf(), json={}).status_code, 401)

        csrf = self.register('Alice')
        thread = self.client.post('/api/threads', headers=csrf, json={
            'title': ' タイトル ', 'content': '本文', 'author': 'spoofed-name',
        })
        self.assertEqual(thread.status_code, 201)
        self.assertEqual(thread.json['title'], 'タイトル')
        self.assertEqual(thread.json['author'], 'alice')
        self.assertTrue(thread.json['author_verified'])
        reply = self.client.post(f"/api/threads/{thread.json['id']}/posts", headers=csrf, json={
            'content': '返信', 'author': 'spoofed-name',
        })
        self.assertEqual(reply.status_code, 201)
        self.assertEqual(reply.json['author'], 'alice')

    def test_logout_revokes_preexisting_cookie_and_rotates_csrf(self):
        old_csrf = self.csrf()
        csrf = self.register()
        self.assertNotEqual(csrf, old_csrf)
        self.assertEqual(self.client.post('/api/threads', headers=old_csrf, json={}).status_code, 403)
        cookie = self.client.get_cookie(app.config['SESSION_COOKIE_NAME']).value
        replay = app.test_client()
        replay.set_cookie(app.config['SESSION_COOKIE_NAME'], cookie)
        self.assertEqual(self.client.post('/api/auth/logout', headers=csrf, json={}).status_code, 200)
        self.assertIsNone(replay.get('/api/auth/session').json['username'])
        self.assertEqual(replay.post('/api/threads', headers=csrf, json={}).status_code, 401)
        login = self.client.post('/api/auth/login', headers=self.csrf(), json={
            'username': 'Alice', 'password': 'a test password!',
        })
        self.assertEqual(login.json['username'], 'alice')

    def test_exact_cors_and_csrf(self):
        headers = {'Origin': ORIGIN, 'Access-Control-Request-Method': 'POST',
                   'Access-Control-Request-Headers': 'content-type,x-csrf-token'}
        preflight = self.client.options('/api/threads', headers=headers)
        self.assertEqual(preflight.headers['Access-Control-Allow-Origin'], ORIGIN)
        self.assertEqual(preflight.headers['Access-Control-Allow-Credentials'], 'true')
        self.assertIn('POST', preflight.headers['Access-Control-Allow-Methods'])
        denied = self.client.options('/api/threads', headers=headers | {'Origin': 'http://localhost:8000'})
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', denied.headers)
        csrf = self.register()
        self.assertEqual(self.client.post('/api/threads', json={}).status_code, 403)
        self.assertEqual(self.client.post('/api/threads', headers=csrf | {'Origin': 'null'}, json={}).status_code, 403)

    def test_body_limit_and_validation(self):
        csrf = self.register()
        invalid = [
            [],
            {'title': ' '*5, 'content': '本文'},
            {'title': 'a'*201, 'content': '本文'},
            {'title': '件名', 'content': 'あ'*5001},
            {'title': '件名', 'content': 42},
            {'title': '件名', 'content': '\x00'},
            {'title': '件名', 'content': '\ud800'},
        ]
        for payload in invalid:
            with self.subTest(payload_type=type(payload)):
                self.assertEqual(self.client.post('/api/threads', headers=csrf, json=payload).status_code, 400)
        self.assertEqual(self.client.post('/api/threads', headers=csrf, data='plain').status_code, 415)
        large = self.client.post('/api/threads', headers=csrf, json={'content': 'x'*65536})
        self.assertEqual(large.status_code, 413)
        self.assertEqual(self.client.get('/api/threads').json, [])

    def test_rate_limit_shared_between_clients_with_a_retry_after(self):
        with patch('security.time.time', return_value=620), self.assertLogs('app', level='WARNING') as logs:
            csrf = self.csrf()
            for _ in range(10):
                response = self.client.post('/api/auth/login', headers=csrf, json={'username': 'wrong'})
                self.assertEqual(response.status_code, 400)
            second = app.test_client()
            rejected = second.post('/api/auth/register', headers={'X-Forwarded-For': '192.0.2.1'}, json={})
            self.assertEqual(rejected.status_code, 429)
            self.assertEqual(rejected.headers['Retry-After'], '580')
        self.assertTrue(any('rate_limit_exceeded' in entry for entry in logs.output))

    def test_api_rate_limit_covers_public_reads(self):
        with patch('security.time.time', return_value=620), self.assertLogs('app', level='WARNING'):
            for _ in range(120):
                self.assertEqual(self.client.get('/api/threads').status_code, 200)
            denied = self.client.get('/api/threads')
            self.assertEqual(denied.status_code, 429)
            self.assertEqual(denied.headers['Retry-After'], '40')
            self.assertEqual(self.client.get('/api/health').status_code, 200)

    def test_post_limit_applies_across_threads_and_replies(self):
        with patch('security.time.time', return_value=620), self.assertLogs('app', level='WARNING') as logs:
            csrf = self.register()
            thread = self.client.post('/api/threads', headers=csrf, json={
                'title': "O'Reilly", 'content': '本文',
            })
            self.assertEqual(thread.status_code, 201)
            self.assertEqual(thread.json['title'], "O'Reilly")
            for _ in range(9):
                reply = self.client.post(f"/api/threads/{thread.json['id']}/posts", headers=csrf,
                                         json={'content': '返信'})
                self.assertEqual(reply.status_code, 201)
            for _ in range(2):
                denied = self.client.post('/api/threads', headers=csrf, json={'title': '件名', 'content': '本文'})
                self.assertEqual(denied.status_code, 429)
                self.assertEqual(denied.headers['Retry-After'], '580')
        events = [json.loads(record.getMessage().removeprefix('security ')) for record in logs.records]
        self.assertEqual([(event['event'], event['scope']) for event in events],
                         [('rate_limit_exceeded', 'post_account')])

    def test_login_failure_logs_structure_without_credentials(self):
        csrf = self.register()
        password = 'log-test-password-should-stay-private'
        with self.assertLogs('app', level='WARNING') as logs:
            response = self.client.post('/api/auth/login', headers=csrf,
                                        json={'username': 'alice', 'password': password})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(len(logs.records), 1)
        message = logs.records[0].getMessage()
        self.assertNotIn(password, message)
        self.assertNotIn(csrf['X-CSRF-Token'], message)
        event = json.loads(message.removeprefix('security '))
        self.assertEqual(event['event'], 'login_failed')
        self.assertEqual(event['endpoint'], 'auth.login')
        self.assertRegex(event['source'], r'^[0-9a-f]{32}$')

    def test_monitor_detects_repeated_login_failures_once_per_window(self):
        with patch('security.time.time', return_value=620):
            csrf = self.register()
            with self.assertLogs('app', level='WARNING') as logs:
                for attempt in range(6):
                    response = self.client.post('/api/auth/login', headers=csrf,
                                                json={'username': 'alice', 'password': 'incorrect password'})
                    self.assertEqual(response.status_code, 401)
                    alerts = [
                        json.loads(record.getMessage().removeprefix('security '))
                        for record in logs.records if 'login_failure_burst' in record.getMessage()
                    ]
                    self.assertEqual(len(alerts), 1 if attempt >= 4 else 0)
        self.assertEqual(alerts[0]['failures'], 5)
        self.assertEqual(alerts[0]['window_seconds'], 600)

    def test_disabled_payments_never_contact_payjp(self):
        csrf = self.register()
        with (patch.dict(app.config, PAYJP_PUBLIC_KEY='', PAYJP_SECRET_KEY=''),
              patch('payments.requests.post') as send):
            self.assertEqual(self.client.get('/api/support/config').json,
                             {'enabled': False, 'test_mode': False})
            self.assertEqual(self.client.post('/api/support', headers=csrf,
                                              json={'amount': 500, 'id': str(uuid4())}).status_code, 503)
            send.assert_not_called()
        self.assertEqual(self.client.get('/api/support').json, [])

    def test_postgresql_schema_upgrade_preserves_existing_posts(self):
        with app.app_context():
            if db.engine.dialect.name != 'postgresql':
                self.skipTest('requires the disposable PostgreSQL database')
            with db.engine.begin() as connection:
                connection.execute(text('ALTER TABLE threads DROP COLUMN author_user_id'))
                connection.execute(text('ALTER TABLE posts DROP COLUMN author_user_id'))
                connection.execute(text("""
                    INSERT INTO threads (id, title, content, author, created_at)
                    VALUES (100, '旧スレッド', '内容', '旧投稿者', CURRENT_TIMESTAMP)
                """))
                connection.execute(text("""
                    INSERT INTO posts (thread_id, content, author, created_at)
                    VALUES (100, '旧返信', '旧投稿者', CURRENT_TIMESTAMP)
                """))
            init_db()
            init_db()

        response = self.client.get('/api/threads/100')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['title'], '旧スレッド')
        self.assertEqual(response.json['posts'][0]['content'], '旧返信')
        self.assertFalse(response.json['author_verified'])
        self.assertFalse(response.json['posts'][0]['author_verified'])
        csrf = self.register()
        self.assertEqual(self.client.post('/api/threads/100/posts', headers=csrf, json={
            'content': '移行後の返信',
        }).status_code, 201)

    @staticmethod
    def flow(status='requires_payment_method', amount=500):
        response = Mock(ok=True, is_redirect=False)
        response.json.return_value = {
            'id': 'pfw_mock', 'amount': amount, 'currency': 'jpy', 'status': status,
            'client_secret': 'pfws_mock',
        }
        return response

    def test_payment_idempotence_ownership_and_server_verified_result(self):
        csrf = self.register()
        support = {'amount': 500, 'id': str(uuid4())}
        status_path = f"/api/support/{support['id']}/status"
        with patch('payments.requests.post', return_value=self.flow()) as create_flow, \
                patch('payments.requests.get', return_value=self.flow()) as get_flow:
            created = self.client.post('/api/support', headers=csrf, json=support)
            self.assertEqual(created.status_code, 200)
            self.assertEqual(created.json['client_secret'], 'pfws_mock')
            self.assertEqual(create_flow.call_args.kwargs['headers']['Idempotency-Key'], support['id'])
            self.assertEqual(self.client.post('/api/support', headers=csrf, json=support).status_code, 200)
            create_flow.assert_called_once()
            self.assertEqual(self.client.post('/api/support', headers=csrf, json=support | {'amount': 501}).status_code, 409)
            second = app.test_client()
            second_csrf = self.register('other_user', client=second)
            self.assertEqual(second.get('/api/support').json, [])
            self.assertEqual(second.post(status_path, headers=second_csrf).status_code, 404)
            self.assertEqual(self.client.post(status_path, headers=csrf, json={'status': 'succeeded'}).json['status'], 'pending')
            get_flow.return_value = self.flow('succeeded', 501)
            self.assertEqual(self.client.post(status_path, headers=csrf).status_code, 502)
            get_flow.return_value = self.flow('succeeded')
            self.assertEqual(self.client.post(status_path, headers=csrf).json['status'], 'succeeded')
            self.assertNotIn('client_secret', self.client.get('/api/support').json[0])
            get_flow.reset_mock()
            self.assertEqual(self.client.post(status_path, headers=csrf).json['status'], 'succeeded')
            get_flow.assert_not_called()

    def test_payment_keeps_idempotency_key_after_transport_failure(self):
        import requests

        csrf = self.register()
        support = {'amount': 500, 'id': str(uuid4())}
        with patch('payments.requests.post', side_effect=[requests.Timeout(), self.flow()]) as create_flow:
            self.assertEqual(self.client.post('/api/support', headers=csrf, json=support).status_code, 502)
            self.assertEqual(self.client.post('/api/support', headers=csrf, json=support).status_code, 200)
        self.assertEqual([call.kwargs['headers']['Idempotency-Key'] for call in create_flow.call_args_list],
                         [support['id'], support['id']])


if __name__ == '__main__':
    unittest.main()

