from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
    'DATABASE_URL',
    'postgresql://postgres:postgres@db:5432/minnaboard'
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JSON_AS_ASCII'] = False

CORS(app, origins=os.getenv('CORS_ORIGIN', 'http://localhost:8080'))

db = SQLAlchemy(app)


# Models
class Thread(db.Model):
    __tablename__ = 'threads'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100), default='匿名')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    posts = db.relationship('Post', backref='thread', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'content': self.content,
            'author': self.author,
            'created_at': self.created_at.isoformat(),
            'post_count': len(self.posts)
        }


class Post(db.Model):
    __tablename__ = 'posts'
    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(db.Integer, db.ForeignKey('threads.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100), default='匿名')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'thread_id': self.thread_id,
            'content': self.content,
            'author': self.author,
            'created_at': self.created_at.isoformat()
        }


# Routes
@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})


@app.route('/api/threads', methods=['GET'])
def get_threads():
    threads = Thread.query.order_by(Thread.created_at.desc()).all()
    return jsonify([thread.to_dict() for thread in threads])


@app.route('/api/threads', methods=['POST'])
def create_thread():
    data = request.json
    thread = Thread(
        title=data.get('title'),
        content=data.get('content'),
        author=data.get('author', '匿名')
    )
    db.session.add(thread)
    db.session.commit()
    return jsonify(thread.to_dict()), 201


@app.route('/api/threads/<int:thread_id>', methods=['GET'])
def get_thread(thread_id):
    thread = Thread.query.get_or_404(thread_id)
    thread_dict = thread.to_dict()
    thread_dict['posts'] = [post.to_dict() for post in thread.posts]
    return jsonify(thread_dict)


@app.route('/api/threads/<int:thread_id>/posts', methods=['POST'])
def create_post(thread_id):
    thread = Thread.query.get_or_404(thread_id)
    data = request.json
    post = Post(
        thread_id=thread_id,
        content=data.get('content'),
        author=data.get('author', '匿名')
    )
    db.session.add(post)
    db.session.commit()
    return jsonify(post.to_dict()), 201


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000, debug=True)

