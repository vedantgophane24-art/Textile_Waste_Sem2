import os
from flask import Flask, render_template, redirect, url_for, flash, request
from flask_login import LoginManager, UserMixin, login_user, logout_user, current_user
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
# Change this line around line 6:
from wtforms import StringField, PasswordField, BooleanField, SubmitField, SelectField, FloatField, TextAreaField, MultipleFileField
from wtforms.validators import DataRequired, Optional
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
from supabase import create_client, Client
from huggingface_hub import InferenceClient

# --- 1. CONFIGURATION & SETUP ---
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = 'a_very_secret_key_for_forms_12345'

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
HF_API_TOKEN = os.environ.get("HF_API_TOKEN")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
hf_client = InferenceClient(model="google/vit-base-patch16-224", token=HF_API_TOKEN, headers={"Content-Type": "image/jpeg"})

# --- 2. AUTHENTICATION SETUP ---
login_manager = LoginManager(app)
login_manager.login_view = 'main.login'

class User(UserMixin):
    def __init__(self, id, username, email, role, center_id=None):
        self.id = id
        self.username = username
        self.email = email
        self.role = role
        self.center_id = center_id

@login_manager.user_loader
def load_user(user_id):
    response = supabase.table('users').select('*').eq('id', user_id).execute()
    if response.data:
        u = response.data[0]
        return User(id=u['id'], username=u['username'], email=u['email'], role=u['role'], center_id=u.get('center_id'))
    return None

# --- 3. FORMS ---
class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    remember_me = BooleanField('Remember Me')
    submit = SubmitField('Sign In')

class RegisterForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    email = StringField('Email', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Register')


    
class DonateForm(FlaskForm):
    donation_type = SelectField('Donation Type', choices=[('clothes', 'Clothes'), ('money', 'Money')])
    ngo_id = SelectField('Select Collection Center', choices=[], coerce=str)
    estimated_weight_kg = FloatField('Estimated Weight (kg)', validators=[Optional()])
    image = MultipleFileField('Upload Images (You can select multiple)', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'webp', 'heic'], 'Images only!')])
    amount = FloatField('Amount', validators=[Optional()])
    currency = SelectField('Currency', choices=[('INR', 'INR'), ('USD', 'USD')], validators=[Optional()])
    description = TextAreaField('Description', validators=[Optional()]) 
    submit = SubmitField('Submit Donation')

class UpdateDonationForm(FlaskForm):
    status = SelectField('Status', choices=[('Received', 'Received'), ('Processing', 'Processing'), ('Dispatched', 'Dispatched / Completed')])
    final_destination = StringField('Sent To (Destination Factory/NGO)')
    remarks = TextAreaField('Processing Remarks (Optional)')
    submit = SubmitField('Update Ledger')

class PostForm(FlaskForm):
    title = StringField('Post Title', validators=[DataRequired()])
    body = TextAreaField('Content / Story', validators=[DataRequired()])
    submit = SubmitField('Publish Post')

# --- 4. AI HELPER FUNCTIONS ---
def classify_image(image_bytes):
    try: return hf_client.image_classification(image_bytes)[0].label
    except Exception as e: return f"Error: {e}"

def map_to_category(raw_ai_label):
    raw = raw_ai_label.lower()
    wearables = ['shirt', 'jean', 'skirt', 'dress', 'suit', 'jacket', 'coat', 'sweatshirt', 't-shirt', 'apparel', 'clothing']
    if any(word in raw for word in wearables): return 'Grade A: Donate to NGOs'
    recyclables = ['cloth', 'fabric', 'wool', 'cotton', 'textile', 'towel', 'blanket', 'knit']
    if any(word in raw for word in recyclables): return 'Grade B: Recycling Plant'
    return 'Grade C: Factory Waste / Downcycling'

# --- 5. ROUTES ---
@app.route('/')
def index():
    all_donations = supabase.table('donations').select('estimated_weight_kg').execute().data
    total_diverted = sum(float(d.get('estimated_weight_kg') or 0) for d in all_donations)
    total_diverted_formatted = "{:.2f}".format(total_diverted)
    return render_template('index.html', title="Home", total_diverted=total_diverted_formatted)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    form = LoginForm()
    if form.validate_on_submit():
        user_data = supabase.table('users').select('*').eq('username', form.username.data).execute().data
        if user_data and check_password_hash(user_data[0]['password_hash'], form.password.data):
            u = user_data[0]
            user_obj = User(id=u['id'], username=u['username'], email=u['email'], role=u['role'], center_id=u.get('center_id'))
            login_user(user_obj, remember=form.remember_me.data)
            flash('Authentication successful.', 'success')
            
            if user_obj.role == 'center_admin':
                return redirect(url_for('main.admin_dashboard'))
            return redirect(url_for('main.index'))
        else:
            flash('Invalid username or password.', 'error')
    return render_template('login.html', title='Sign In', form=form)

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        hashed_pw = generate_password_hash(form.password.data)
        try:
            supabase.table('users').insert({
                "username": form.username.data, 
                "email": form.email.data.lower(), 
                "password_hash": hashed_pw,  
                "role": "donor" 
            }).execute()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('main.login'))
        except:
            flash('Error: Username or Email might already exist.', 'error')
    return render_template('register.html', title='Register', form=form)

@app.route('/logout')
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))

@app.route('/donate', methods=['GET', 'POST'])
def donate():
    if not current_user.is_authenticated:
        flash('Please log in to donate.', 'warning')
        return redirect(url_for('main.login'))
        
    form = DonateForm()
    centers = supabase.table('centers').select('*').execute().data
    form.ngo_id.choices = [(str(c['id']), c['center_name']) for c in centers]

    if form.validate_on_submit():
        # Get the list of all files uploaded
        files = request.files.getlist(form.image.name)
        
        # Filter out empty submissions (if they hit submit without uploading anything)
        valid_files = [f for f in files if f.filename != '']
        
        if not valid_files:
            # Manual entry (No images uploaded)
            record = {
                "donor_id": current_user.id, 
                "center_id": form.ngo_id.data, 
                "estimated_weight_kg": form.estimated_weight_kg.data or 0,
                "ai_predicted_category": "Manual Entry / No Image", 
                "final_verified_category": "Pending AI", 
                "status": "Pending Drop-off"
            }
            supabase.table('donations').insert(record).execute()
            flash('Success! Donation logged manually (No Image).', 'success')
        else:
            # MULTIPLE IMAGE PROCESSING
            num_items = len(valid_files)
            total_weight = form.estimated_weight_kg.data or 0
            
            # Divide the total weight evenly so the dashboard math stays accurate
            weight_per_item = total_weight / num_items if num_items > 0 else 0
            
            ai_results = []
            
            for file in valid_files:
                image_bytes = file.read()
                raw_label = classify_image(image_bytes)
                cat = map_to_category(raw_label)
                
                record = {
                    "donor_id": current_user.id, 
                    "center_id": form.ngo_id.data, 
                    "estimated_weight_kg": weight_per_item,
                    "ai_predicted_category": raw_label, 
                    "final_verified_category": cat, 
                    "status": "Pending Drop-off"
                }
                supabase.table('donations').insert(record).execute()
                
                # Create a summary of what the AI found
                ai_results.append(f"[{raw_label} -> {cat.split(':')[0]}]")
            
            flash(f'Success! Processed {num_items} items. AI Detected: {", ".join(ai_results)}', 'success')
            
        return redirect(url_for('main.index'))
    else:
        # The Bug Catcher
        if request.method == 'POST':
            for field_name, errors in form.errors.items():
                for error in errors:
                    flash(f"Form Error ({getattr(form, field_name).label.text}): {error}", 'error')
        
    return render_template('donate.html', title='Donate', form=form)


@app.route('/admin_dashboard')
def admin_dashboard():
    if not current_user.is_authenticated or current_user.role != 'center_admin':
        return redirect(url_for('main.index'))
    all_local_donations = supabase.table('donations').select('*').eq('center_id', current_user.center_id).execute().data
    pending_items = [d for d in all_local_donations if d['status'] != 'Dispatched']
    completed_items = [d for d in all_local_donations if d['status'] == 'Dispatched']
    total_kg_processed = sum(float(d.get('estimated_weight_kg') or 0) for d in completed_items)
    total_kg_pending = sum(float(d.get('estimated_weight_kg') or 0) for d in pending_items)
    return render_template('admin_dashboard.html', title='Facility Command Center', pending_count=len(pending_items), completed_count=len(completed_items), total_kg_processed="{:.2f}".format(total_kg_processed), total_kg_pending="{:.2f}".format(total_kg_pending))

@app.route('/admin_donations', methods=['GET', 'POST'])
def admin_donations():
    if not current_user.is_authenticated or current_user.role != 'center_admin':
        return redirect(url_for('main.index'))
    form = UpdateDonationForm()
    if form.validate_on_submit() and request.method == 'POST':
        donation_id = request.form.get('donation_id')
        supabase.table('donations').update({
            'status': form.status.data,
            'final_destination': form.final_destination.data,
            'remarks': form.remarks.data
        }).eq('id', donation_id).execute()
        flash('Item successfully processed and ledger updated.', 'success')
        return redirect(url_for('main.admin_donations'))
    queue = supabase.table('donations').select('*, users(username)').eq('center_id', current_user.center_id).order('created_at', desc=True).execute().data
    return render_template('admin_donations.html', title='Processing Ledger', queue=queue, form=form)

@app.route('/find_ngo')
def find_ngo():
    centers = supabase.table('centers').select('*').execute().data
    mapped_centers = [{'name': c['center_name'], 'address': c['location_address'], 'latitude': '13.0827', 'longitude': '80.2707'} for c in centers]
    return render_template('find_ngo.html', title='Find Centers', ngos=mapped_centers)

@app.route('/leaderboard')
def leaderboard():
    lb_data = supabase.table('user_leaderboard').select('*').limit(10).execute().data
    top_waste = [{'username': row['username'], 'total_waste_diverted_kg': row['total_items_donated'] * 2.5} for row in lb_data]
    return render_template('leaderboard.html', title='Leaderboard', top_waste_donators=top_waste, top_money_donators=[])

@app.route('/articles')
def articles():
    return render_template('articles.html', title='Articles')

@app.route('/events')
def events():
    return render_template('events.html', title='Events')

@app.route('/recycling_process')
def recycling_process(): 
    return render_template('recycling_process.html', title='Recycling Process')

@app.route('/profile')
def profile():
    if not current_user.is_authenticated:
        flash('Please log in to view your profile.', 'warning')
        return redirect(url_for('main.login'))
    user_donations = supabase.table('donations').select('*').eq('donor_id', current_user.id).order('created_at', desc=True).execute().data
    centers_data = supabase.table('centers').select('*').execute().data
    centers_dict = {c['id']: c['center_name'] for c in centers_data}
    return render_template('profile.html', title='My Profile', donations=user_donations, centers_dict=centers_dict)

@app.route('/create_post', methods=['GET', 'POST'])
def create_post():
    if not current_user.is_authenticated or current_user.role not in ['center_admin', 'super_admin']:
        flash('Access Denied: You must be an Administrator to post community updates.', 'error')
        return redirect(url_for('main.index'))
    form = PostForm()
    if form.validate_on_submit():
        flash(f'Success! "{form.title.data}" has been published to the community board.', 'success')
        return redirect(url_for('main.articles'))
    return render_template('create_post.html', title='Create New Post', form=form)

# --- 6. URL RULES ---
app.add_url_rule('/login', endpoint='main.login', view_func=login)
app.add_url_rule('/register', endpoint='main.register', view_func=register)
app.add_url_rule('/logout', endpoint='main.logout', view_func=logout)
app.add_url_rule('/donate', endpoint='main.donate', view_func=donate)
app.add_url_rule('/find_ngo', endpoint='main.find_ngo', view_func=find_ngo)
app.add_url_rule('/leaderboard', endpoint='main.leaderboard', view_func=leaderboard)
app.add_url_rule('/articles', endpoint='main.articles', view_func=articles)
app.add_url_rule('/events', endpoint='main.events', view_func=events)
app.add_url_rule('/', endpoint='main.index', view_func=index)
app.add_url_rule('/profile', endpoint='main.profile', view_func=profile)
app.add_url_rule('/recycling_process', endpoint='main.recycling_process', view_func=recycling_process)
app.add_url_rule('/create_post', endpoint='main.create_post', view_func=create_post)
app.add_url_rule('/admin_dashboard', endpoint='main.admin_dashboard', view_func=admin_dashboard)
app.add_url_rule('/admin_donations', endpoint='main.admin_donations', view_func=admin_donations)

if __name__ == '__main__':
    app.run(debug=True)