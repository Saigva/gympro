from flask import Flask, render_template, redirect, url_for, request, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import uuid

app = Flask(__name__)
app.config['SECRET_KEY'] = 'super-secret-key'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///gym.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# --- Моделі Бази Даних ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    qr_token = db.Column(db.String(100), unique=True, nullable=False)
    weekly_goal = db.Column(db.Integer, default=3) # Нове поле: ціль днів на тиждень
    visits = db.relationship('Visit', backref='user', lazy=True)

class Visit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    entry_time = db.Column(db.DateTime, nullable=False, default=datetime.now)
    exit_time = db.Column(db.DateTime, nullable=True)
    duration = db.Column(db.Integer, nullable=True)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Маршрути ---
@app.route('/')
def index():
    people_in_gym = Visit.query.filter_by(exit_time=None).count()
    return render_template('index.html', people_in_gym=people_in_gym)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        is_admin = True if request.form.get('is_admin') == 'on' else False
        
        if User.query.filter_by(username=username).first():
            flash('Користувач вже існує.', 'warning')
            return redirect(url_for('register'))
        
        new_user = User(
            username=username, 
            password=generate_password_hash(password, method='pbkdf2:sha256'),
            is_admin=is_admin,
            qr_token=uuid.uuid4().hex
        )
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        return redirect(url_for('dashboard'))
    return render_template('login.html', action='Register')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('admin' if user.is_admin else 'dashboard'))
        flash('Невірний логін або пароль.', 'danger')
    return render_template('login.html', action='Login')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/dashboard', methods=['GET', 'POST'])
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for('admin'))
        
    # Обробка зміни цілі
    if request.method == 'POST':
        new_goal = request.form.get('weekly_goal')
        if new_goal and new_goal.isdigit():
            current_user.weekly_goal = int(new_goal)
            db.session.commit()
            flash('Ціль успішно оновлено!', 'success')
            return redirect(url_for('dashboard'))

    completed_visits = [v for v in current_user.visits if v.duration is not None]
    
    # Загальна статистика
    total_time = sum(v.duration for v in completed_visits)
    avg_time = round(total_time / len(completed_visits)) if completed_visits else 0
    
    # Статистика за поточний тиждень
    today = datetime.now()
    start_of_week = today - timedelta(days=today.weekday())
    start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
    
    week_visits = [v for v in completed_visits if v.entry_time >= start_of_week]
    # Рахуємо унікальні дні відвідувань
    days_visited_this_week = len(set(v.entry_time.date() for v in week_visits))
    goal_met = days_visited_this_week >= current_user.weekly_goal

    # Всі візити для таблиці (сортування від нових до старих)
    all_visits = sorted(current_user.visits, key=lambda x: x.entry_time, reverse=True)

    return render_template('dashboard.html', 
                           visits=all_visits,
                           total_time=total_time,
                           avg_time=avg_time,
                           days_visited=days_visited_this_week,
                           goal_met=goal_met)

@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        return "Доступ заборонено", 403
    
    people_in_gym = Visit.query.filter_by(exit_time=None).count()
    today_date = datetime.today().date()
    today_visits = Visit.query.filter(db.func.date(Visit.entry_time) == today_date).count()
    
    all_completed = Visit.query.filter(Visit.duration.isnot(None)).all()
    avg_duration = sum(v.duration for v in all_completed) / len(all_completed) if all_completed else 0
    
    # Дані для графіків
    dow_counts = [0] * 7 # ПН, ВТ, СР, ЧТ, ПТ, СБ, НД
    hour_counts = [0] * 24 # 00:00 - 23:00
    
    for v in all_completed:
        dow_counts[v.entry_time.weekday()] += 1
        hour_counts[v.entry_time.hour] += 1
        
    return render_template('admin.html', 
                           people_in_gym=people_in_gym, 
                           today_visits=today_visits,
                           avg_duration=round(avg_duration),
                           dow_counts=dow_counts,
                           hour_counts=hour_counts)

@app.route('/admin/scan', methods=['POST'])
@login_required
def scan():
    if not current_user.is_admin:
        return "Доступ заборонено", 403
        
    token = request.form.get('qr_token')
    user = User.query.filter_by(qr_token=token).first()
    
    if not user:
        flash('Код недійсний. Користувача не знайдено!', 'danger')
        return redirect(url_for('admin'))
        
    active_visit = Visit.query.filter_by(user_id=user.id, exit_time=None).first()
    
    if active_visit:
        active_visit.exit_time = datetime.now()
        duration_delta = active_visit.exit_time - active_visit.entry_time
        active_visit.duration = int(duration_delta.total_seconds() / 60)
        flash(f'Клієнт {user.username} вийшов. Час: {active_visit.duration} хв.', 'success')
    else:
        new_visit = Visit(user_id=user.id, entry_time=datetime.now())
        db.session.add(new_visit)
        flash(f'Клієнт {user.username} увійшов.', 'success')
        
    db.session.commit()
    return redirect(url_for('admin'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)