import os
from datetime import datetime, timedelta, timezone

import click
from dotenv import load_dotenv
from flask import Flask, g, jsonify
from sqlalchemy import URL, text
from werkzeug.middleware.proxy_fix import ProxyFix

from payments import init_payments
from security import db, init_security, json_object, login_required, rate_limit, text_field

load_dotenv()


def database_url():
    configured_url = os.getenv('DATABASE_URL')
    if configured_url:
        # Keep existing PostgreSQL connection strings usable with psycopg 3.
        if configured_url.startswith('postgresql://'):
            return configured_url.replace('postgresql://', 'postgresql+psycopg://', 1)
        return configured_url
    password = os.environ['DB_PASSWORD']
    if len(password) < 16 or password.lower() in {'postgres', 'password'}:
        raise ValueError('DB_PASSWORD must contain at least 16 characters')
    return URL.create(
        'postgresql+psycopg', username=os.getenv('DB_USER', 'postgres'),
        password=password, host=os.getenv('DB_HOST', 'localhost'),
        port=5432, database=os.getenv('DB_NAME', 'minnaboard'),
    )


app = Flask(__name__)
secret_key = os.environ['BOARD_SECRET_KEY']
if len(secret_key.encode()) < 32:
    raise ValueError('BOARD_SECRET_KEY must contain at least 32 bytes')
app.config.update(
    DEBUG=False,
    SECRET_KEY=secret_key,
    SESSION_COOKIE_NAME='minnaboard_session',
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.getenv('BOARD_LOCAL_HTTP') != '1',
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    SESSION_REFRESH_EACH_REQUEST=False,
    SQLALCHEMY_DATABASE_URI=database_url(),
    SQLALCHEMY_ENGINE_OPTIONS={'hide_parameters': True, 'pool_pre_ping': True},
    MAX_CONTENT_LENGTH=64 * 1024,
    CORS_ORIGIN=os.getenv('CORS_ORIGIN', ''),
)
trusted_proxy_hops = int(os.getenv('TRUSTED_PROXY_HOPS', '0'))
if trusted_proxy_hops > 0:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=trusted_proxy_hops, x_proto=trusted_proxy_hops)
db.init_app(app)
init_security(app)
init_payments(app)


def utc_now():
    # Existing database columns store UTC without a timezone.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Thread(db.Model):
    __tablename__ = 'threads'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100), default='匿名')
    author_user_id = db.Column(db.Integer, db.ForeignKey('board_users.id'))
    created_at = db.Column(db.DateTime, default=utc_now)
    posts = db.relationship('Post', backref='thread', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'content': self.content,
            'author': self.author,
            'author_verified': self.author_user_id is not None,
            'created_at': self.created_at.isoformat(),
            'post_count': len(self.posts)
        }


class Post(db.Model):
    __tablename__ = 'posts'
    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(db.Integer, db.ForeignKey('threads.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100), default='匿名')
    author_user_id = db.Column(db.Integer, db.ForeignKey('board_users.id'))
    created_at = db.Column(db.DateTime, default=utc_now)

    def to_dict(self):
        return {
            'id': self.id,
            'thread_id': self.thread_id,
            'content': self.content,
            'author': self.author,
            'author_verified': self.author_user_id is not None,
            'created_at': self.created_at.isoformat()
        }


@app.get('/api/health')
def health():
    with db.engine.connect() as connection:
        connection.execute(text('SELECT 1'))
    return jsonify(status='ok')


@app.get('/api/threads')
def get_threads():
    threads = db.session.scalars(db.select(Thread).order_by(Thread.created_at.desc())).all()
    return jsonify([thread.to_dict() for thread in threads])


@app.post('/api/threads')
@login_required
def create_thread():
    rate_limit('post_source', g.source, 30, 600)
    rate_limit('post_account', g.user.id, 10, 600)
    data = json_object()
    thread = Thread(
        title=text_field(data, 'title', 'タイトル', 200),
        content=text_field(data, 'content', '本文', 5000),
        author=g.user.username,
        author_user_id=g.user.id,
    )
    db.session.add(thread)
    db.session.commit()
    return jsonify(thread.to_dict()), 201


@app.get('/api/threads/<int:thread_id>')
def get_thread(thread_id):
    thread = db.get_or_404(Thread, thread_id)
    return jsonify(thread.to_dict() | {'posts': [post.to_dict() for post in thread.posts]})


@app.post('/api/threads/<int:thread_id>/posts')
@login_required
def create_post(thread_id):
    rate_limit('post_source', g.source, 30, 600)
    rate_limit('post_account', g.user.id, 10, 600)
    thread = db.get_or_404(Thread, thread_id)
    post = Post(
        thread_id=thread.id,
        content=text_field(json_object(), 'content', '本文', 5000),
        author=g.user.username,
        author_user_id=g.user.id,
    )
    db.session.add(post)
    db.session.commit()
    return jsonify(post.to_dict()), 201


def init_db():
    """Create the database schema and upgrade existing PostgreSQL posts."""
    with db.engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            # Serialize schema updates when multiple backend instances start together.
            connection.execute(text('SELECT pg_advisory_xact_lock(57492361)'))
        db.metadata.create_all(connection)
        if connection.dialect.name == 'postgresql':
            connection.execute(text("""
                ALTER TABLE threads ADD COLUMN IF NOT EXISTS author_user_id
                INTEGER REFERENCES board_users(id)
            """))
            connection.execute(text("""
                ALTER TABLE posts ADD COLUMN IF NOT EXISTS author_user_id
                INTEGER REFERENCES board_users(id)
            """))


@app.cli.command('init-db')
def init_db_command():
    """Create or upgrade the database schema."""
    init_db()
    click.echo('Database schema ready.')


if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(host='127.0.0.1', port=5000, debug=False)

