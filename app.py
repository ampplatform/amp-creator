from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, 'amp.db')

app = Flask(__name__)
app.config['SECRET_KEY'] = 'change-this-to-a-random-secret-key-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{DB_PATH}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

class User(UserMixin, db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100))
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Clip(db.Model):
    __tablename__ = 'clip'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    talking_points = db.Column(db.Text)
    video_filename = db.Column(db.String(300))
    tracking_link = db.Column(db.String(500))
    pay_rate = db.Column(db.String(100))
    deadline = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

class Claim(db.Model):
    __tablename__ = 'claim'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    clip_id = db.Column(db.Integer, db.ForeignKey('clip.id'), nullable=False)
    status = db.Column(db.String(50), default='claimed')
    claimed_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='claims')
    clip = db.relationship('Clip', backref='claims')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

def setup_database():
    try:
        with app.app_context():
            db.create_all()
            if not User.query.filter_by(email='admin@amp.tn').first():
                admin = User(
                    email='admin@amp.tn',
                    name='Admin',
                    password_hash=generate_password_hash('changeme123'),
                    is_admin=True
                )
                db.session.add(admin)
                db.session.commit()
                print('Created admin user')
    except Exception as e:
        print(f'Database setup error: {e}')

# Run setup on every request until the table exists
@app.before_request
def ensure_db():
    if not hasattr(app, '_db_ready'):
        setup_database()
        app._db_ready = True

@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin'))
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('index'))
        flash('Invalid email or password')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for('admin'))
    clips = Clip.query.filter_by(is_active=True).order_by(Clip.created_at.desc()).all()
    claimed_ids = [c.clip_id for c in current_user.claims]
    return render_template('dashboard.html', clips=clips, claimed_ids=claimed_ids)

@app.route('/claim/<int:clip_id>', methods=['POST'])
@login_required
def claim_clip(clip_id):
    existing = Claim.query.filter_by(user_id=current_user.id, clip_id=clip_id).first()
    if not existing:
        claim = Claim(user_id=current_user.id, clip_id=clip_id, status='claimed')
        db.session.add(claim)
        db.session.commit()
        flash('Clip claimed. Download it and post with the tracking link.')
    return redirect(url_for('dashboard'))

@app.route('/mark_posted/<int:clip_id>', methods=['POST'])
@login_required
def mark_posted(clip_id):
    claim = Claim.query.filter_by(user_id=current_user.id, clip_id=clip_id).first()
    if claim:
        claim.status = 'posted'
        db.session.commit()
        flash('Marked as posted.')
    return redirect(url_for('dashboard'))

@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    clips = Clip.query.order_by(Clip.created_at.desc()).all()
    creators = User.query.filter_by(is_admin=False).all()
    return render_template('admin.html', clips=clips, creators=creators)

@app.route('/admin/add_clip', methods=['GET', 'POST'])
@login_required
def add_clip():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        talking_points = request.form.get('talking_points')
        tracking_link = request.form.get('tracking_link')
        pay_rate = request.form.get('pay_rate')
        deadline = request.form.get('deadline')
        video = request.files.get('video')
        filename = None
        if video and video.filename:
            filename = secure_filename(video.filename)
            video.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        clip = Clip(
            title=title,
            description=description,
            talking_points=talking_points,
            video_filename=filename,
            tracking_link=tracking_link,
            pay_rate=pay_rate,
            deadline=deadline
        )
        db.session.add(clip)
        db.session.commit()
        flash('Clip added.')
        return redirect(url_for('admin'))
    return render_template('add_clip.html')

@app.route('/admin/add_creator', methods=['GET', 'POST'])
@login_required
def add_creator():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = request.form.get('email')
        name = request.form.get('name')
        password = request.form.get('password')
        if User.query.filter_by(email=email).first():
            flash('Email already exists.')
        else:
            user = User(
                email=email,
                name=name,
                password_hash=generate_password_hash(password),
                is_admin=False
            )
            db.session.add(user)
            db.session.commit()
            flash(f'Creator {email} added.')
            return redirect(url_for('admin'))
    return render_template('add_creator.html')

@app.route('/uploads/<filename>')
@login_required
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/toggle_clip/<int:clip_id>')
@login_required
def toggle_clip(clip_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    clip = Clip.query.get_or_404(clip_id)
    clip.is_active = not clip.is_active
    db.session.commit()
    return redirect(url_for('admin'))

if __name__ == '__main__':
    setup_database()
    app.run(debug=True, host='0.0.0.0', port=5000)
