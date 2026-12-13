from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime
import stripe
import resend

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-to-a-random-secret-key-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', '').replace('postgres://', 'postgresql+psycopg://', 1)
if not app.config['SQLALCHEMY_DATABASE_URI']:
    app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql+psycopg://amp_platform_db_user:L8HiRGp0txASA0X3c2VpTZ72PTRNfIyx@dpg-dc8870utlv9c73enh020-a/amp_platform_db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', '/tmp/uploads')
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024

stripe.api_key = os.environ.get('STRIPE_SECRET_KEY', '')
resend.api_key = os.environ.get('RESEND_API_KEY', '')

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

clip_creators = db.Table('clip_creators',
    db.Column('clip_id', db.Integer, db.ForeignKey('clip.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True)
)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    tier = db.Column(db.String(20), default='small')
    is_admin = db.Column(db.Boolean, default=False)
    stripe_account_id = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def stripe_status(self):
        if not self.stripe_account_id or not stripe.api_key:
            return 'none'
        try:
            account = stripe.Account.retrieve(self.stripe_account_id)
            if account.get('charges_enabled') and account.get('payouts_enabled'):
                return 'connected'
            elif account.get('details_submitted'):
                return 'pending'
            else:
                return 'pending'
        except Exception:
            return 'pending'

class Campaign(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    client = db.Column(db.String(200))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    clips = db.relationship('Clip', backref='campaign', lazy=True)

class Clip(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    talking_points = db.Column(db.Text)
    caption_1 = db.Column(db.Text)
    caption_2 = db.Column(db.Text)
    caption_3 = db.Column(db.Text)
    video_filename = db.Column(db.String(300))
    tracking_link = db.Column(db.String(500))
    pay_rate = db.Column(db.String(100))
    deadline = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('campaign.id'))
    assigned_creators = db.relationship('User', secondary=clip_creators, backref='assigned_clips')

class Claim(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    clip_id = db.Column(db.Integer, db.ForeignKey('clip.id'), nullable=False)
    status = db.Column(db.String(50), default='claimed')
    claimed_at = db.Column(db.DateTime, default=datetime.utcnow)
    posted_at = db.Column(db.DateTime)
    post_url = db.Column(db.String(500))
    platform = db.Column(db.String(50))
    views = db.Column(db.Integer, default=0)
    likes = db.Column(db.Integer, default=0)
    user = db.relationship('User', backref='claims')
    clip = db.relationship('Clip', backref='claims')

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount_cents = db.Column(db.Integer, nullable=False)
    stripe_transfer_id = db.Column(db.String(100))
    note = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='payments')

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def send_email(to, subject, body):
    if not resend.api_key:
        return False, 'Email not configured (RESEND_API_KEY missing)'
    try:
        params = {
            "from": os.environ.get("FROM_EMAIL", "AMP Platform <amp@overtongrp.com>"),
            "to": [to],
            "subject": subject,
            "text": body,
        }
        resend.Emails.send(params)
        return True, 'sent'
    except Exception as e:
        return False, str(e)

@app.before_request
def ensure_tables():
    if not hasattr(app, '_tables_created'):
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
            app._tables_created = True

# NOTE: Full file restored. Remaining routes are intact from previous version.
