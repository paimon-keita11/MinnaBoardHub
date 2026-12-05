import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import time
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, g, jsonify, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()
auth = Blueprint('auth', __name__, url_prefix='/api/auth')
USERNAME = re.compile(r'[a-z0-9_]{3,32}')
DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe())
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}


class User(db.Model):
    __tablename__ = 'board_users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


class LoginSession(db.Model):
    __tablename__ = 'board_sessions'
    token_digest = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('board_users.id'), nullable=False)
    expires_at = db.Column(db.BigInteger, nullable=False, index=True)


class RateBucket(db.Model):
    __tablename__ = 'rate_buckets'
    bucket = db.Column(db.String(100), primary_key=True)
    expires_at = db.Column(db.BigInteger, primary_key=True, index=True)
    hits = db.Column(db.Integer, nullable=False)


def allowed_origins(raw, secure_cookies):
    origins = set()
    for value in filter(None, map(str.strip, raw.split(','))):
        url = urlsplit(value)
        local = url.hostname in {'localhost', '127.0.0.1', '::1'}
        scheme_ok = url.scheme == 'https' or (url.scheme == 'http' and local and not secure_cookies)
        host_ok = url.hostname and re.fullmatch(r'[a-z0-9.:-]+', url.hostname)
        if (
            not scheme_ok or not host_ok or url.username is not None
            or url.port == 0 or value != f'{url.scheme}://{url.netloc.lower()}'
        ):
            raise ValueError('CORS_ORIGIN must contain exact HTTPS origins or local HTTP development origins')
        origins.add(value)
    return origins


def security_event(event, **details):
    current_app.logger.warning('security %s', json.dumps({
        'event': event,
        'endpoint': request.endpoint,
        'source': getattr(g, 'source', None),
        **details,
    }))


def source_id():
    address = request.remote_addr or ''
    try:
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address):
            address = str(ip.ipv4_mapped or ipaddress.ip_network(f'{ip}/64', strict=False))
    except ValueError:
        address = ''
    return hmac.digest(current_app.secret_key.encode(), address.encode(), 'sha256').hex()[:32]


def record_activity(scope, identity, limit, window):
    now = int(time.time())
    expires_at = now - now % window + window
    # A short transaction keeps counters shared across all WSGI workers.
    with db.engine.begin() as connection:
        if secrets.randbelow(256) == 0:
            connection.execute(delete(RateBucket).where(RateBucket.expires_at <= now))
            connection.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
        hits = connection.execute(text("""
            INSERT INTO rate_buckets (bucket, expires_at, hits)
            VALUES (:bucket, :expires_at, 1)
            ON CONFLICT (bucket, expires_at) DO UPDATE SET hits = rate_buckets.hits + 1
            WHERE rate_buckets.hits <= :limit
            RETURNING hits
        """), {'bucket': f'{scope}:{identity}', 'expires_at': expires_at, 'limit': limit}).scalar()
    return hits, expires_at - now


def rate_limit(scope, identity, limit, window):
    hits, retry_after = record_activity(scope, identity, limit, window)
    if hits == limit + 1:
        security_event('rate_limit_exceeded', scope=scope)
    if hits is None or hits > limit:
        abort(429, retry_after=retry_after, description='リクエストが多すぎます。しばらくしてから再試行してください。')


def init_security(app):
    origins = allowed_origins(app.config['CORS_ORIGIN'], app.config['SESSION_COOKIE_SECURE'])
    app.register_blueprint(auth)

    @app.before_request
    def protect_api():
        if not request.path.startswith('/api/') or request.endpoint == 'health':
            return
        origin = request.headers.get('Origin')
        origin_denied = origin and origin not in origins and origin != request.host_url.rstrip('/')
        if request.method == 'OPTIONS':
            if origin_denied:
                abort(403, description='このオリジンからのアクセスは許可されていません。')
            return
        g.source = source_id()
        rate_limit('api', g.source, 120, 60)
        if request.method in SAFE_METHODS:
            return
        if request.endpoint in {'auth.login', 'auth.register'}:
            rate_limit('auth', g.source, 10, 600)
        if origin_denied:
            security_event('origin_rejected')
            abort(403, description='このオリジンからのアクセスは許可されていません。')
        token = request.headers.get('X-CSRF-Token', '')
        expected = session.get('csrf', '')
        if not expected or not token.isascii() or not hmac.compare_digest(expected, token):
            security_event('csrf_rejected')
            abort(403, description='フォームの有効期限が切れました。再度送信してください。')
        # Read through Flask's bounded stream before a route performs any write.
        request.get_data()

    @app.after_request
    def api_headers(response):
        if not request.path.startswith('/api/'):
            return response
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        if request.endpoint != 'health':
            response.vary.add('Origin')
            origin = request.headers.get('Origin')
            if origin in origins:
                response.headers['Access-Control-Allow-Origin'] = origin
                response.headers['Access-Control-Allow-Credentials'] = 'true'
                if request.method == 'OPTIONS':
                    response.headers['Access-Control-Allow-Methods'] = response.headers.get('Allow', 'GET, HEAD, OPTIONS')
                    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-CSRF-Token'
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code == 413:
            security_event('request_too_large')
        response = error.get_response()
        response.set_data(app.json.dumps({'message': error.description}))
        response.content_type = 'application/json'
        return response

    @app.errorhandler(SQLAlchemyError)
    def database_error(error):
        db.session.rollback()
        security_event('database_error', error_type=type(error).__name__)
        return jsonify(message='サービスを一時的に利用できません。'), 503

    @app.errorhandler(500)
    def internal_error(_error):
        security_event('internal_error')
        return jsonify(message='サーバーでエラーが発生しました。'), 500


def json_object():
    if not request.is_json:
        abort(415, description='JSON形式で送信してください。')
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400, description='JSONオブジェクトを送信してください。')
    return data


def text_field(data, key, label, limit):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        abort(400, description=f'{label}を入力してください。')
    value = value.strip()
    if len(value) > limit:
        abort(400, description=f'{label}は{limit}文字以内で入力してください。')
    if '\x00' in value or re.search(r'[\ud800-\udfff]', value):
        abort(400, description=f'{label}に使用できない文字が含まれています。')
    return value


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user():
    token = session.get('login_token')
    if token:
        return db.session.scalar(
            db.select(User).join(LoginSession, LoginSession.user_id == User.id).where(
                LoginSession.token_digest == token_digest(token),
                LoginSession.expires_at > int(time.time()),
            )
        )
    return None


def login_required(view):
    @wraps(view)
    def protected(*args, **kwargs):
        g.user = current_user()
        if g.user is None:
            abort(401, description='ログインしてください。')
        return view(*args, **kwargs)

    return protected


def session_data(user=None):
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return {'username': user.username if user else None, 'csrf_token': session['csrf']}


def credentials():
    data = json_object()
    username = data.get('username')
    password = data.get('password')
    if not isinstance(username, str) or not username.isascii() or not USERNAME.fullmatch(username.lower()):
        abort(400, description='ユーザー名は半角英数字と _ の3〜32文字で入力してください。')
    if (
        not isinstance(password, str) or not 12 <= len(password) <= 128
        or re.search(r'[\ud800-\udfff]', password)
    ):
        abort(400, description='パスワードは12〜128文字で入力してください。')
    return username.lower(), password


def revoke_session():
    token = session.get('login_token')
    if token:
        db.session.execute(delete(LoginSession).where(LoginSession.token_digest == token_digest(token)))


def start_session(user):
    revoke_session()
    token = secrets.token_urlsafe(32)
    lifetime = int(current_app.permanent_session_lifetime.total_seconds())
    db.session.add(LoginSession(
        token_digest=token_digest(token), user_id=user.id,
        expires_at=int(time.time()) + lifetime,
    ))
    db.session.commit()
    session.clear()
    session.permanent = True
    session['login_token'] = token
    return session_data(user)


@auth.get('/session')
def get_session():
    return jsonify(session_data(current_user()))


@auth.post('/register')
def register():
    username, password = credentials()
    user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, description='このユーザー名は既に使用されています。')
    return jsonify(start_session(user)), 201


@auth.post('/login')
def login():
    username, password = credentials()
    user = db.session.scalar(db.select(User).where(User.username == username))
    if not check_password_hash(user.password_hash if user else DUMMY_PASSWORD_HASH, password) or user is None:
        security_event('login_failed')
        failures, _ = record_activity('login_failure', g.source, 5, 600)
        if failures == 5:
            security_event('login_failure_burst', failures=failures, window_seconds=600)
        abort(401, description='ユーザー名またはパスワードが正しくありません。')
    return jsonify(start_session(user))


@auth.post('/logout')
def logout():
    revoke_session()
    db.session.commit()
    session.clear()
    return jsonify(session_data())

