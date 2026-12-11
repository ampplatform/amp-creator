from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
import smtplib
from email.mime.text import MIMEText
from datetime import datetime
import stripe

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-to-a-random-secret-key-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'postgresql+psycopg://amp_platform_db_user:L8HiRGp0txASA0X3c2VpTZ72PTRNfIyx@dpg-dc8870utlv9c73enh020-a/amp_platform_db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', '/tmp/uploads')
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024

app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')
app.config['MAIL_FROM'] = os.environ.get('MAIL_FROM', 'noreply@amp.tn')

stripe.api_key = os.environ.get('STRIPE_SECRET_KEY', '')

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
    return User.query.get(int(user_id))

def send_email(to, subject, body):
    username = app.config['MAIL_USERNAME']
    password = app.config['MAIL_PASSWORD']
    if not username or not password:
        print(f'Email not configured. Would send to {to}: {subject}')
        return False
    try:
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = app.config['MAIL_FROM']
        msg['To'] = to
        with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
            server.starttls()
            server.login(username, password)
            server.send_message(msg)
            print(f'Email sent to {to}')
            return True
    except Exception as e:
        print(f'Email failed to {to}: {e}')
        return False

with app.app_context():
    db.drop_all()
    db.create_all()
    admin = User(
        email='admin@amp.tn',
        name='Admin',
        password_hash=generate_password_hash('changeme123'),
        is_admin=True
    )
    db.session.add(admin)
    db.session.commit()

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

@app.route('/settings')
@login_required
def settings():
    if not current_user.is_admin:
        return redirect(url_for('profile'))
    return render_template('settings.html')

@app.route('/profile')
@login_required
def profile():
    if current_user.is_admin:
        return redirect(url_for('settings'))
    return render_template('profile.html')

@app.route('/change_password', methods=['POST'])
@login_required
def change_password():
    current = request.form.get('current_password')
    new_pw = request.form.get('new_password')
    confirm = request.form.get('confirm_password')
    if not check_password_hash(current_user.password_hash, current):
        flash('Current password is wrong.')
    elif new_pw != confirm:
        flash('New passwords do not match.')
    elif len(new_pw) < 6:
        flash('Password must be at least 6 characters.')
    else:
        current_user.password_hash = generate_password_hash(new_pw)
        db.session.commit()
        flash('Password updated.')
    return redirect(url_for('settings') if current_user.is_admin else url_for('profile'))

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for('admin'))
    claimed_ids = [c.clip_id for c in current_user.claims]
    clips = Clip.query.filter(
        Clip.is_active == True,
        Clip.assigned_creators.any(id=current_user.id),
        ~Clip.id.in_(claimed_ids) if claimed_ids else True
    ).order_by(Clip.created_at.desc()).all()
    return render_template('dashboard.html', clips=clips, claimed_ids=claimed_ids)

@app.route('/performance')
@login_required
def performance():
    if current_user.is_admin:
        return redirect(url_for('admin'))
    my_claims = Claim.query.filter_by(user_id=current_user.id).order_by(Claim.claimed_at.desc()).all()
    return render_template('performance.html', my_claims=my_claims)

@app.route('/claim/<int:clip_id>', methods=['POST'])
@login_required
def claim_clip(clip_id):
    clip = Clip.query.get_or_404(clip_id)
    if current_user not in clip.assigned_creators:
        flash('This clip is not assigned to you.')
        return redirect(url_for('dashboard'))
    existing = Claim.query.filter_by(user_id=current_user.id, clip_id=clip_id).first()
    if not existing:
        claim = Claim(user_id=current_user.id, clip_id=clip_id, status='claimed')
        db.session.add(claim)
        db.session.commit()
        flash('Clip claimed. Download it and post with the tracking link.')
    return redirect(url_for('performance'))

@app.route('/mark_posted/<int:clip_id>', methods=['POST'])
@login_required
def mark_posted(clip_id):
    claim = Claim.query.filter_by(user_id=current_user.id, clip_id=clip_id, status='claimed').first()
    if claim:
        claim.status = 'posted'
        claim.posted_at = datetime.utcnow()
        claim.post_url = request.form.get('post_url')
        claim.platform = request.form.get('platform')
        db.session.commit()
        flash('Marked as posted. Thanks.')
    return redirect(url_for('dashboard'))

@app.route('/add_platform/<int:clip_id>', methods=['POST'])
@login_required
def add_platform(clip_id):
    clip = Clip.query.get_or_404(clip_id)
    if current_user not in clip.assigned_creators:
        flash('This clip is not assigned to you.')
        return redirect(url_for('performance'))
    claim = Claim(user_id=current_user.id, clip_id=clip_id, status='posted')
    claim.posted_at = datetime.utcnow()
    claim.post_url = request.form.get('post_url')
    claim.platform = request.form.get('platform')
    db.session.add(claim)
    db.session.commit()
    flash(f'Added {claim.platform} post for this clip.')
    return redirect(url_for('performance'))

@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    clips = Clip.query.order_by(Clip.created_at.desc()).all()
    creators = User.query.filter_by(is_admin=False).all()
    recent_claims = Claim.query.order_by(Claim.claimed_at.desc()).limit(20).all()
    campaigns = Campaign.query.order_by(Campaign.created_at.desc()).all()
    return render_template('admin.html', clips=clips, creators=creators, recent_claims=recent_claims, campaigns=campaigns)

@app.route('/admin/report')
@login_required
def admin_report():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    campaign_id = request.args.get('campaign_id', type=int)
    campaigns = Campaign.query.order_by(Campaign.name).all()
    query = Claim.query
    selected_campaign = None
    if campaign_id:
        selected_campaign = Campaign.query.get(campaign_id)
        if selected_campaign:
            clip_ids = [c.id for c in selected_campaign.clips]
            query = query.filter(Claim.clip_id.in_(clip_ids))
    all_claims = query.order_by(Claim.claimed_at.desc()).all()
    posts = [c for c in all_claims if c.status == 'posted']
    total_claims = len(all_claims)
    total_posts = len(posts)
    total_views = sum(p.views or 0 for p in posts)
    total_likes = sum(p.likes or 0 for p in posts)
    unique_creators = len(set(c.user_id for c in all_claims))
    by_platform = {}
    for p in posts:
        plat = p.platform or 'Unknown'
        by_platform[plat] = by_platform.get(plat, 0) + (p.views or 0)
    return render_template('report.html', all_claims=all_claims, total_claims=total_claims, total_posts=total_posts, total_views=total_views, total_likes=total_likes, unique_creators=unique_creators, by_platform=by_platform, campaigns=campaigns, selected_campaign=selected_campaign)

@app.route('/admin/update_metrics/<int:claim_id>', methods=['POST'])
@login_required
def update_metrics(claim_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    claim = Claim.query.get_or_404(claim_id)
    try:
        claim.views = int(request.form.get('views') or 0)
        claim.likes = int(request.form.get('likes') or 0)
    except:
        pass
    db.session.commit()
    flash('Metrics updated.')
    return redirect(request.referrer or url_for('admin_report'))

@app.route('/admin/campaigns', methods=['GET', 'POST'])
@login_required
def manage_campaigns():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        name = request.form.get('name')
        client = request.form.get('client')
        notes = request.form.get('notes')
        if name:
            campaign = Campaign(name=name, client=client, notes=notes)
            db.session.add(campaign)
            db.session.commit()
            flash(f'Campaign "{name}" created.')
        return redirect(url_for('manage_campaigns'))
    campaigns = Campaign.query.order_by(Campaign.created_at.desc()).all()
    return render_template('campaigns.html', campaigns=campaigns)

@app.route('/admin/add_clip', methods=['GET', 'POST'])
@login_required
def add_clip():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    creators = User.query.filter_by(is_admin=False).order_by(User.name).all()
    campaigns = Campaign.query.filter_by(is_active=True).order_by(Campaign.name).all()
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        talking_points = request.form.get('talking_points')
        caption_1 = request.form.get('caption_1')
        caption_2 = request.form.get('caption_2')
        caption_3 = request.form.get('caption_3')
        tracking_link = request.form.get('tracking_link')
        pay_rate = request.form.get('pay_rate')
        deadline = request.form.get('deadline')
        campaign_id = request.form.get('campaign_id', type=int)
        selected_ids = request.form.getlist('creators')
        video = request.files.get('video')
        filename = None
        if video and video.filename:
            filename = secure_filename(video.filename)
            video.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        clip = Clip(
            title=title,
            description=description,
            talking_points=talking_points,
            caption_1=caption_1,
            caption_2=caption_2,
            caption_3=caption_3,
            video_filename=filename,
            tracking_link=tracking_link,
            pay_rate=pay_rate,
            deadline=deadline,
            campaign_id=campaign_id if campaign_id else None
        )
        for uid in selected_ids:
            user = User.query.get(int(uid))
            if user and not user.is_admin:
                clip.assigned_creators.append(user)
        db.session.add(clip)
        db.session.commit()
        notified = 0
        for creator in clip.assigned_creators:
            if send_email(
                creator.email,
                f'New clip available: {title}',
                f'A new clip has been assigned to you on AMP.\n\nTitle: {title}\n\nLog in to claim it: https://amp-platform.onrender.com'
            ):
                notified += 1
        flash(f'Clip added and assigned to {len(clip.assigned_creators)} creators. {notified} notified.')
        return redirect(url_for('admin'))
    return render_template('add_clip.html', creators=creators, campaigns=campaigns)

@app.route('/admin/clip/<int:clip_id>/assign', methods=['GET', 'POST'])
@login_required
def assign_creators(clip_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    clip = Clip.query.get_or_404(clip_id)
    all_creators = User.query.filter_by(is_admin=False).order_by(User.name).all()
    if request.method == 'POST':
        selected_ids = [int(x) for x in request.form.getlist('creators')]
        for uid in selected_ids:
            user = User.query.get(uid)
            if user and user not in clip.assigned_creators and not user.is_admin:
                clip.assigned_creators.append(user)
        db.session.commit()
        flash(f'Updated creators who can see "{clip.title}".')
        return redirect(url_for('admin'))
    return render_template('assign_creators.html', clip=clip, all_creators=all_creators)

@app.route('/admin/add_creator', methods=['GET', 'POST'])
@login_required
def add_creator():
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = request.form.get('email')
        name = request.form.get('name')
        password = request.form.get('password')
        phone = request.form.get('phone')
        tier = request.form.get('tier', 'small')
        if User.query.filter_by(email=email).first():
            flash('Email already exists.')
        else:
            user = User(
                email=email,
                name=name,
                phone=phone,
                tier=tier,
                password_hash=generate_password_hash(password),
                is_admin=False
            )
            db.session.add(user)
            db.session.commit()
            flash(f'Creator {email} added ({tier}).')
            return redirect(url_for('admin'))
    return render_template('add_creator.html')

@app.route('/admin/edit_creator/<int:user_id>', methods=['GET', 'POST'])
@login_required
def edit_creator(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    creator = User.query.get_or_404(user_id)
    if creator.is_admin:
        flash('Cannot edit admin accounts this way.')
        return redirect(url_for('admin'))
    if request.method == 'POST':
        new_email = request.form.get('email')
        existing = User.query.filter_by(email=new_email).first()
        if existing and existing.id != creator.id:
            flash('That email is already in use by another account.')
        else:
            creator.name = request.form.get('name')
            creator.email = new_email
            creator.phone = request.form.get('phone')
            creator.tier = request.form.get('tier', 'small')
            new_password = request.form.get('password')
            if new_password:
                creator.password_hash = generate_password_hash(new_password)
            db.session.commit()
            flash(f'Creator {creator.email} updated.')
            return redirect(url_for('admin'))
    return render_template('edit_creator.html', creator=creator)

@app.route('/admin/delete_creator/<int:user_id>', methods=['POST'])
@login_required
def delete_creator(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    creator = User.query.get_or_404(user_id)
    if creator.is_admin:
        flash('Cannot delete admin accounts.')
        return redirect(url_for('admin'))
    name = creator.name or creator.email
    db.session.delete(creator)
    db.session.commit()
    flash(f'Creator {name} deleted.')
    return redirect(url_for('admin'))

@app.route('/admin/pay/<int:user_id>', methods=['POST'])
@login_required
def pay_creator(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    creator = User.query.get_or_404(user_id)
    if creator.stripe_status() != 'connected':
        flash('This creator has not fully connected their Stripe account yet.')
        return redirect(url_for('admin'))
    try:
        amount_dollars = float(request.form.get('amount', 0))
        amount_cents = int(amount_dollars * 100)
        if amount_cents <= 0:
            flash('Enter a valid amount.')
            return redirect(url_for('admin'))
        note = request.form.get('note', '') or 'Payment from AMP'
        transfer = stripe.Transfer.create(
            amount=amount_cents,
            currency='usd',
            destination=creator.stripe_account_id,
            description=note
        )
        payment = Payment(
            user_id=creator.id,
            amount_cents=amount_cents,
            stripe_transfer_id=transfer.id,
            note=note
        )
        db.session.add(payment)
        db.session.commit()
        flash(f'Sent ${amount_dollars:.2f} to {creator.name or creator.email}. Transfer ID: {transfer.id}')
    except Exception as e:
        flash(f'Payment failed: {str(e)}')
    return redirect(url_for('admin'))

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

@app.route('/connect_stripe')
@login_required
def connect_stripe():
    if current_user.is_admin:
        return redirect(url_for('admin'))
    if not stripe.api_key:
        flash('Stripe is not configured yet.')
        return redirect(url_for('profile'))
    try:
        if not current_user.stripe_account_id:
            account = stripe.Account.create(
                type='express',
                country='US',
                email=current_user.email,
                capabilities={'transfers': {'requested': True}}
            )
            current_user.stripe_account_id = account.id
            db.session.commit()
        account_link = stripe.AccountLink.create(
            account=current_user.stripe_account_id,
            refresh_url='https://amp-platform.onrender.com/connect_stripe',
            return_url='https://amp-platform.onrender.com/profile',
            type='account_onboarding'
        )
        return redirect(account_link.url)
    except Exception as e:
        flash(f'Stripe error: {str(e)}')
        return redirect(url_for('profile'))

if __name__ == '__main__':
    app.run(debug=True)
