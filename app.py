from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
from bson import ObjectId
from bson.errors import InvalidId
from datetime import datetime
import os
from functools import wraps

app = Flask(__name__)
app.secret_key = 'your-secret-key-change-this-in-production'

# MongoDB Atlas connection - Replace with your connection string
MONGO_URI = "mongodb+srv://hello:Gnana123@voting.8vt5bip.mongodb.net/?retryWrites=true&w=majority&appName=voting"
client = MongoClient(MONGO_URI)
db = client.survey_portal

# Collections
users = db.users
surveys = db.surveys
responses = db.responses

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('user_type') != 'admin':
            flash('Admin access required')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        
        # Check if user already exists
        if users.find_one({'$or': [{'username': username}, {'email': email}]}):
            flash('Username or email already exists')
            return render_template('register.html')
        
        # Create new user
        hashed_password = generate_password_hash(password)
        user_data = {
            'username': username,
            'email': email,
            'password': hashed_password,
            'user_type': 'user',
            'created_at': datetime.now()
        }
        users.insert_one(user_data)
        flash('Registration successful! Please login.')
        return redirect(url_for('index'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        # Render login page
        return render_template('index.html')
    
    username = request.form['username']
    password = request.form['password']
    
    # Check for admin credentials
    if username == 'admin' and password == 'admin123':
        session['user_id'] = 'admin'
        session['username'] = 'admin'
        session['user_type'] = 'admin'
        return redirect(url_for('admin_dashboard'))
    
    # Check for regular user
    user = users.find_one({'username': username})
    if user and check_password_hash(user['password'], password):
        session['user_id'] = str(user['_id'])
        session['username'] = user['username']
        session['user_type'] = 'user'
        return redirect(url_for('user_dashboard'))
    
    flash('Invalid username or password')
    return redirect(url_for('login'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/user-dashboard')
@login_required
def user_dashboard():
    if session.get('user_type') != 'user':
        return redirect(url_for('admin_dashboard'))
    
    # Get all available surveys
    available_surveys = list(surveys.find({'status': 'active'}))
    
    # Get surveys already taken by this user
    user_responses = list(responses.find({'user_id': session['user_id']}))
    taken_survey_ids = [resp['survey_id'] for resp in user_responses]
    
    # Filter out already taken surveys
    for survey in available_surveys:
        survey['taken'] = str(survey['_id']) in taken_survey_ids
    
    return render_template('user_dashboard.html', surveys=available_surveys)

@app.route('/admin-dashboard')
@admin_required
def admin_dashboard():
    all_surveys = list(surveys.find())
    for survey in all_surveys:
        # Count responses for each survey
        response_count = responses.count_documents({'survey_id': str(survey['_id'])})
        survey['response_count'] = response_count
    # Aggregate metrics
    total_surveys = len(all_surveys)
    total_responses = sum(s.get('response_count', 0) for s in all_surveys)
    active_surveys = sum(1 for s in all_surveys if s.get('status') == 'active')
    
    return render_template(
        'admin_dashboard.html', 
        surveys=all_surveys,
        total_surveys=total_surveys,
        total_responses=total_responses,
        active_surveys=active_surveys
    )

@app.route('/create-survey', methods=['GET', 'POST'])
@admin_required
def create_survey():
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        questions = []
        
        # Process questions
        question_count = int(request.form.get('question_count', 0))
        for i in range(question_count):
            question_text = request.form.get(f'question_{i}')
            question_type = request.form.get(f'type_{i}')
            
            question_data = {
                'question': question_text,
                'type': question_type
            }
            
            # Add options for multiple choice questions
            if question_type == 'multiple_choice':
                options = []
                option_count = int(request.form.get(f'option_count_{i}', 0))
                for j in range(option_count):
                    option = request.form.get(f'option_{i}_{j}')
                    if option:
                        options.append(option)
                question_data['options'] = options
            
            questions.append(question_data)
        
        survey_data = {
            'title': title,
            'description': description,
            'questions': questions,
            'status': 'active',
            'created_at': datetime.now(),
            'created_by': session['username']
        }
        
        surveys.insert_one(survey_data)
        flash('Survey created successfully!')
        return redirect(url_for('admin_dashboard'))
    
    return render_template('create_survey.html')

@app.route('/take-survey/<survey_id>')
@login_required
def take_survey(survey_id):
    if session.get('user_type') != 'user':
        flash('Only users can take surveys')
        return redirect(url_for('admin_dashboard'))
    
    # Check if user already took this survey
    existing_response = responses.find_one({
        'user_id': session['user_id'],
        'survey_id': survey_id
    })
    
    if existing_response:
        flash('You have already taken this survey')
        return redirect(url_for('user_dashboard'))
    
    try:
        survey_obj_id = ObjectId(survey_id)
    except (InvalidId, TypeError):
        flash('Invalid survey link')
        return redirect(url_for('user_dashboard'))
    survey = surveys.find_one({'_id': survey_obj_id})
    if not survey:
        flash('Survey not found')
        return redirect(url_for('user_dashboard'))
    
    return render_template('take_survey.html', survey=survey)

@app.route('/submit-survey/<survey_id>', methods=['POST'])
@login_required
def submit_survey(survey_id):
    if session.get('user_type') != 'user':
        flash('Only users can submit surveys')
        return redirect(url_for('admin_dashboard'))
    
    # Check if user already took this survey
    existing_response = responses.find_one({
        'user_id': session['user_id'],
        'survey_id': survey_id
    })
    
    if existing_response:
        flash('You have already taken this survey')
        return redirect(url_for('user_dashboard'))
    
    try:
        survey_obj_id = ObjectId(survey_id)
    except (InvalidId, TypeError):
        flash('Invalid survey link')
        return redirect(url_for('user_dashboard'))
    survey = surveys.find_one({'_id': survey_obj_id})
    if not survey:
        flash('Survey not found')
        return redirect(url_for('user_dashboard'))
    
    # Collect responses
    answers = []
    for i, question in enumerate(survey['questions']):
        answer = request.form.get(f'answer_{i}')
        answers.append({
            'question': question['question'],
            'answer': answer
        })
    
    # Save response
    response_data = {
        'user_id': session['user_id'],
        'survey_id': survey_id,
        'answers': answers,
        'submitted_at': datetime.now()
    }
    
    responses.insert_one(response_data)
    flash('Survey submitted successfully!')
    return redirect(url_for('user_dashboard'))

@app.route('/survey-statistics/<survey_id>')
@admin_required
def survey_statistics(survey_id):
    try:
        survey_obj_id = ObjectId(survey_id)
    except (InvalidId, TypeError):
        flash('Invalid survey ID')
        return redirect(url_for('admin_dashboard'))
    survey = surveys.find_one({'_id': survey_obj_id})
    if not survey:
        flash('Survey not found')
        return redirect(url_for('admin_dashboard'))
    
    # Get all responses for this survey
    survey_responses = list(responses.find({'survey_id': survey_id}))
    
    # Process statistics
    stats = []
    for i, question in enumerate(survey['questions']):
        question_stats = {
            'question': question['question'],
            'type': question['type'],
            'total_responses': len(survey_responses)
        }
        
        if question['type'] == 'multiple_choice':
            # Count each option
            option_counts = {}
            for option in question.get('options', []):
                option_counts[option] = 0
            
            for response in survey_responses:
                if i < len(response['answers']):
                    answer = response['answers'][i]['answer']
                    if answer in option_counts:
                        option_counts[answer] += 1
            
            question_stats['option_counts'] = option_counts
        else:
            # For text questions, just list all answers
            answers = []
            for response in survey_responses:
                if i < len(response['answers']):
                    answer = response['answers'][i]['answer']
                    if answer:
                        answers.append(answer)
            question_stats['answers'] = answers
        
        stats.append(question_stats)
    
    return render_template('survey_statistics.html', survey=survey, stats=stats)

@app.route('/delete-survey/<survey_id>')
@admin_required
def delete_survey(survey_id):
    # Delete survey and all its responses
    try:
        survey_obj_id = ObjectId(survey_id)
    except (InvalidId, TypeError):
        flash('Invalid survey ID')
        return redirect(url_for('admin_dashboard'))
    surveys.delete_one({'_id': survey_obj_id})
    responses.delete_many({'survey_id': survey_id})
    flash('Survey deleted successfully!')
    return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    app.run(debug=True)