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
import uuid

# --- 1. CONFIGURATION & SETUP ---
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = 'a_very_secret_key_for_forms_12345'


SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
HUGGING_FACE_TOKEN = os.getenv("HUGGING_FACE_TOKEN")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
hf_client = InferenceClient(model="google/vit-base-patch16-224", token=HUGGING_FACE_TOKEN, headers={"Content-Type": "image/jpeg"})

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

class StoreItemForm(FlaskForm):
    title = StringField('Product Title', validators=[DataRequired()])
    description = TextAreaField('Description', validators=[DataRequired()])
    price_inr = FloatField('Price (INR)', validators=[DataRequired()])
    
    # For the Recycling Center (they upload new photos of the upcycled clothes)
    image = FileField('Upload New Product Photo', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'webp', 'heic'])])
    
    # For Normal NGOs (they select from the clothes users already donated)
    donation_id = SelectField('Select Donated Item from Inventory', choices=[], coerce=str, validators=[Optional()])
    
    submit = SubmitField('Publish to Store')



# --- 4. AI HELPER FUNCTIONS ---
def classify_image(image_bytes):
    try: return hf_client.image_classification(image_bytes)[0].label
    except Exception as e: return f"Error: {e}"

def map_to_category(raw_ai_label):
    raw = raw_ai_label.lower()
    
    # Grade A: Wearable clothes go to Collection Centers for Donation
    wearables = [
        'shirt', 'jean', 'skirt', 'dress', 'suit', 'jacket', 'coat', 
        'sweatshirt', 't-shirt', 'apparel', 'clothing', 'sock', 'sweater', 
        'trouser', 'pant', 'short', 'blouse', 'cardigan', 'vest', 'tie', 
        'scarf', 'glove', 'beanie', 'hat', 'cap', 'legging', 'hoodie', 
        'pullover', 'garment', 'pajama', 'robe', 'swimwear', 'activewear'
    ]
    if any(word in raw for word in wearables): 
        return 'Grade A: Donate to NGOs'
    
    # Grade B: Recyclable fabrics and household textiles go to Recycling Plants
    recyclables = [
        'cloth', 'fabric', 'wool', 'cotton', 'textile', 'towel', 'blanket', 
        'knit', 'denim', 'polyester', 'silk', 'linen', 'fleece', 'canvas', 
        'rag', 'curtain', 'drape', 'bedsheet', 'sheet', 'pillowcase', 
        'quilt', 'duvet', 'yarn', 'thread'
    ]
    if any(word in raw for word in recyclables): 
        return 'Grade B: Recycling Plant'
        
    # Grade C: Shoes, belts, leather, rubber, bags, and unidentified waste
    # If the AI detects something not in the lists above (like 'sneaker', 'belt', 'backpack'), 
    # it naturally defaults to this factory downcycling bucket.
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

import uuid # Add this at the very top of app.py with your other imports!

@app.route('/donate', methods=['GET', 'POST'])
def donate():
    if not current_user.is_authenticated:
        flash('Please log in to donate.', 'warning')
        return redirect(url_for('main.login'))
        
    form = DonateForm()
    # Only let users manually select normal NGOs from the dropdown
    ngos = supabase.table('centers').select('*').eq('center_type', 'ngo').execute().data
    form.ngo_id.choices = [(str(c['id']), c['center_name']) for c in ngos]

    # Dynamically find the hidden Recycling Center ID
    recycler_data = supabase.table('centers').select('id').eq('center_type', 'recycler').execute().data
    recycler_id = recycler_data[0]['id'] if recycler_data else None

    if form.validate_on_submit():
        files = request.files.getlist(form.image.name)
        valid_files = [f for f in files if f.filename != '']
        
        if not valid_files:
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
            num_items = len(valid_files)
            total_weight = form.estimated_weight_kg.data or 0
            weight_per_item = total_weight / num_items if num_items > 0 else 0
            
            ai_results = []
            
            for file in valid_files:
                image_bytes = file.read()
                
                # 1. Ask AI to Grade the Image
                raw_label = classify_image(image_bytes)
                cat = map_to_category(raw_label)
                
                # 2. Upload the actual image to Supabase Storage
                # We generate a random filename so nothing gets overwritten
                file_extension = file.filename.split('.')[-1]
                random_filename = f"{uuid.uuid4().hex}.{file_extension}"
                
                # Upload to our new 'donation_images' bucket
                supabase.storage.from_('donation_images').upload(
                    path=random_filename, 
                    file=image_bytes, 
                    file_options={"content-type": file.content_type}
                )
                
                # Get the public URL so we can show it on the store later
                public_image_url = supabase.storage.from_('donation_images').get_public_url(random_filename)
                
                # 3. SPLIT ROUTING LOGIC: Override the user's choice if it's Grade B!
                assigned_center = form.ngo_id.data
                if 'Grade B' in cat and recycler_id:
                    assigned_center = recycler_id # Force it to the Recycler!
                
                # 4. Save everything to the database
                record = {
                    "donor_id": current_user.id, 
                    "center_id": assigned_center, 
                    "estimated_weight_kg": weight_per_item,
                    "ai_predicted_category": raw_label, 
                    "final_verified_category": cat, 
                    "status": "Pending Drop-off",
                    "image_url": public_image_url # Save the photo link!
                }
                supabase.table('donations').insert(record).execute()
                ai_results.append(f"[{raw_label} -> {cat.split(':')[0]}]")
            
            flash(f'Success! Processed {num_items} items. AI Detected: {", ".join(ai_results)}', 'success')
            
        return redirect(url_for('main.index'))
    else:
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


@app.route('/store/thrift')
def store_thrift():
    # Fetch all available items sold by normal NGOs
    items = supabase.table('store_items').select('*, centers!inner(center_name, center_type)').eq('centers.center_type', 'ngo').eq('status', 'Available').execute().data
    return render_template('store.html', title='Premium Thrift Store', items=items, store_type='thrift')

@app.route('/store/upcycled')
def store_upcycled():
    # Fetch all available items sold by the Recycling Center
    items = supabase.table('store_items').select('*, centers!inner(center_name, center_type)').eq('centers.center_type', 'recycler').eq('status', 'Available').execute().data
    return render_template('store.html', title='Upcycled Eco-Store', items=items, store_type='upcycled')

@app.route('/buy/<item_id>')
def buy_item(item_id):
    if not current_user.is_authenticated:
        flash('Please log in to purchase items.', 'warning')
        return redirect(url_for('main.login'))
        
    # Mark the item as Sold!
    supabase.table('store_items').update({'status': 'Sold'}).eq('id', item_id).execute()
    flash('Purchase successful! Thank you for supporting the circular economy.', 'success')
    
    # Redirect back to the page they came from
    return redirect(request.referrer or url_for('main.index'))

@app.route('/admin_store', methods=['GET', 'POST'])
def admin_store():
    if not current_user.is_authenticated or current_user.role != 'center_admin':
        return redirect(url_for('main.index'))
        
    form = StoreItemForm()
    
    # Check if this admin is an NGO or a Recycler
    center_info = supabase.table('centers').select('center_type').eq('id', current_user.center_id).execute().data
    is_recycler = center_info[0]['center_type'] == 'recycler' if center_info else False
    
    # If NGO, populate the dropdown with clothes they have "Received"
    if not is_recycler:
        donations = supabase.table('donations').select('*').eq('center_id', current_user.center_id).eq('status', 'Received').execute().data
        form.donation_id.choices = [(str(d['id']), f"ID: {str(d['id'])[:8]} - {d['ai_predicted_category']}") for d in donations]
        
    if form.validate_on_submit() and request.method == 'POST':
        image_url = ""
        
        if is_recycler:
            # Recyclers MUST upload a new photo of the upcycled product
            if form.image.data:
                file = form.image.data
                file_extension = file.filename.split('.')[-1]
                random_filename = f"store_{uuid.uuid4().hex}.{file_extension}"
                supabase.storage.from_('donation_images').upload(
                    path=random_filename, 
                    file=file.read(), 
                    file_options={"content-type": file.content_type}
                )
                image_url = supabase.storage.from_('donation_images').get_public_url(random_filename)
            else:
                flash('Recycling centers must upload a photo of the new product.', 'error')
                return redirect(url_for('main.admin_store'))
        else:
            # NGOs use the photo from the original donor
            donation_data = supabase.table('donations').select('image_url').eq('id', form.donation_id.data).execute().data
            image_url = donation_data[0]['image_url'] if donation_data else ""
            
        # Save the new product to the Storefront Database
        record = {
            "center_id": current_user.center_id,
            "donation_id": None if is_recycler else form.donation_id.data,
            "title": form.title.data,
            "description": form.description.data,
            "price_inr": form.price_inr.data,
            "image_url": image_url,
            "status": "Available"
        }
        supabase.table('store_items').insert(record).execute()
        flash('Item successfully published to the storefront!', 'success')
        return redirect(url_for('main.admin_store'))
        
    # Fetch what this center is currently selling
    active_listings = supabase.table('store_items').select('*').eq('center_id', current_user.center_id).eq('status', 'Available').execute().data
        
    return render_template('admin_store.html', title='Manage Storefront', form=form, is_recycler=is_recycler, listings=active_listings)

# Add the URL Rule at the very bottom of app.py!
app.add_url_rule('/admin_store', endpoint='main.admin_store', view_func=admin_store)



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
app.add_url_rule('/store/thrift', endpoint='main.store_thrift', view_func=store_thrift)
app.add_url_rule('/store/upcycled', endpoint='main.store_upcycled', view_func=store_upcycled)
app.add_url_rule('/buy/<item_id>', endpoint='main.buy_item', view_func=buy_item)


if __name__ == '__main__':
    app.run(debug=True)