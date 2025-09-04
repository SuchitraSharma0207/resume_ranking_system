# app.py
from flask import Flask, render_template, url_for, request, session, redirect, abort, jsonify
from werkzeug.utils import secure_filename
import os, re, fitz, io, pathlib, requests
import spacy
from datetime import datetime
from database import db
from models import User, Resume, Job, Application
from Job_post import job_post
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from pip._vendor import cachecontrol
import google.auth.transport.requests
from dotenv import load_dotenv 

# --- App setup ---
app = Flask(__name__)
load_dotenv()
app.secret_key = "Resume_screening"
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
client_secrets_file = os.getenv("GOOGLE_CLIENT_SECRET")
flow = Flow.from_client_secrets_file(
    client_secrets_file=client_secrets_file,
    scopes=["https://www.googleapis.com/auth/userinfo.profile", "https://www.googleapis.com/auth/userinfo.email", "openid"],
    redirect_uri="http://127.0.0.1:5000/callback"
)

# Upload folder
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploaded_resumes')

# Postgres DB URI
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:Sweetu%40123@localhost/resume_ranking'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# Load Spacy resume parser model (use your model path)
print("Loading Resume Parser model...")
nlp = spacy.load('en_core_web_sm')   # or your custom model path
print("Model loaded")

# Register job blueprint
app.register_blueprint(job_post, url_prefix="/HR1")

# helpers
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ['docx', 'pdf']

# --- Routes ---

@app.route('/')
def index():
    return render_template("index.html")

@app.route('/signup', methods=["POST"])
def signup():
    name = request.form.get('name')
    email = request.form.get('email')
    password = request.form.get('password')

    if User.query.filter_by(email=email).first():
        return render_template("index.html", errMsg="Email already registered")

    new_user = User(name=name, email=email, password=password)
    db.session.add(new_user)
    db.session.commit()
    return render_template("index.html", successMsg="User Created Successfully!")

@app.route('/emp')
def emp():
    if 'user_id' in session and 'user_name' in session:
        return render_template("EmployeeDashboard.html")
    return render_template("index.html", errMsg="Login First")

@app.route('/login')
def login():
    authorization_url, state = flow.authorization_url()
    session["state"] = state
    return redirect(authorization_url)

@app.route("/callback")
def callback():
    flow.fetch_token(authorization_response=request.url)

    if session.get("state") != request.args.get("state"):
        abort(500)

    credentials = flow.credentials
    request_session = requests.session()
    cached_session = cachecontrol.CacheControl(request_session)
    token_request = google.auth.transport.requests.Request(session=cached_session)

    id_info = id_token.verify_oauth2_token(
        id_token=credentials._id_token,
        request=token_request,
        audience=GOOGLE_CLIENT_ID
    )

    google_id = id_info.get("sub")
    name = id_info.get("name")
    email = id_info.get("email")

    # find/create user in Postgres
    user = User.query.filter_by(email=email).first()
    if not user:
        user = User(name=name, email=email, google_id=google_id)
        db.session.add(user)
        db.session.commit()

    session["user_id"] = user.id       # store postgres integer id
    session["user_name"] = user.name
    session["user_email"] = user.email

    return redirect("/emp")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/uploadResume", methods=["POST"])
def upload_resume():
    if 'user_id' not in session:
        return redirect(url_for("index"))

    file = request.files.get('resume')
    if not file or not allowed_file(file.filename):
        return render_template("EmployeeDashboard.html", errorMsg="Invalid file type")

    filename = secure_filename(file.filename)
    upload_folder = app.config['UPLOAD_FOLDER']
    os.makedirs(upload_folder, exist_ok=True)
    filepath = os.path.join(upload_folder, filename)

    # remove old resume (if any)
    old_resume = Resume.query.filter_by(user_id=session['user_id']).first()
    if old_resume:
        try:
            if old_resume.resume_path and os.path.exists(os.path.join('static', old_resume.resume_path)):
                os.remove(os.path.join('static', old_resume.resume_path))
        except Exception:
            pass
        db.session.delete(old_resume)
        db.session.commit()

    file.save(filepath)

    # read and parse resume text
    doc = fitz.open(filepath)
    text = ""
    for page in doc:
        text += page.get_text()

    parsed = nlp(text)
    dic = {}
    for ent in parsed.ents:
        dic.setdefault(ent.label_, []).append(ent.text)

    value_name = dic.get('NAME', [""])[0] if dic.get('NAME') else None
    value_linkedin = re.sub('\n', '', dic.get('LINKEDIN LINK', [""])[0]) if dic.get('LINKEDIN LINK') else None
    value_skills = dic.get('SKILLS') or []
    value_certificate = dic.get('CERTIFICATION') or []
    value_workedAs = dic.get('WORKED AS') or []
    value_experience = dic.get('YEARS OF EXPERIENCE') or []
    resume_data_annotated = ' '.join([val for values in dic.values() for val in values])

    # store resume row
    resume = Resume(
        user_id=session['user_id'],
        name=value_name,
        linkedin=value_linkedin,
        skills=value_skills,
        certifications=value_certificate,
        worked_as=value_workedAs,
        experience=value_experience,
        appear=0,
        resume_title=filename,
        resume_annotated=resume_data_annotated,
        resume_data=text
    )
    db.session.add(resume)
    db.session.commit()

    return render_template("EmployeeDashboard.html", successMsg="Resume Uploaded and Parsed Successfully")

@app.route('/viewdetails', methods=['POST', 'GET'])
def viewdetails():
    employee_id = request.form.get('employee_id')
    if not employee_id:
        abort(400, "Employee ID missing")
    try:
        emp_id = int(employee_id)
    except ValueError:
        abort(400, "Invalid Employee ID")

    # Fetch the resume
    res = Resume.query.filter_by(user_id=emp_id).first()
    if not res:
        return jsonify({"error": "No resume found for this employee"}), 404

    # --- Text-based extraction ---
    import re
    text = res.resume_data

    # Extract name (first non-empty line)
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    value_name = lines[0] if lines else "N/A"

    # Extract LinkedIn
    linkedin_match = re.search(r'linkedin\.com\/[^\s]+', text, re.I)
    value_linkedin = linkedin_match.group(0) if linkedin_match else "N/A"

    # Extract skills
    skills_match = re.search(r'Skills\s*[:\-]?\s*(.+)', text, re.I)
    value_skills = [s.strip() for s in skills_match.group(1).split(',')] if skills_match else []

    # Extract certifications
    cert_match = re.search(r'Certification[s]?\s*[:\-]?\s*(.+)', text, re.I)
    value_certifications = [c.strip() for c in cert_match.group(1).split(',')] if cert_match else []

    print("Resume fetched for employee_id:", emp_id)  # debug

    return jsonify({
        "name": value_name,
        "linkedin_link": value_linkedin,
        "skills": value_skills,
        "certificate": value_certifications
    })

@app.route('/HR', methods=['GET', 'POST'])
def HR():
    if request.method == 'POST':
        code = request.form.get('response')

        # Check the HR code directly
        if code == "777" or code == "111":
             # Fetch all resumes from DB
            resumes = Resume.query.all()
            data = []
            for r in resumes:
                data.append({
                    "user_id": r.user_id,              # ID to pass to modal
                    "Name": r.name or "N/A",
                    "Email": r.user.email if r.user else "N/A",  # if you have a User relationship
                    "skills": ', '.join(r.skills) if r.skills else "",
                    "certificate": ', '.join(r.certifications) if r.certifications else ""
                })
            return render_template("CompanyDashboard.html")
        else:
            message = "Incorrect ID. Try Again !!"
            return render_template('form.html', message=message)

    # GET request
    return render_template('form.html')
    
@app.route('/HR_Homepage', methods=['GET', 'POST'])
def HR_Homepage():
     # Fetch all applications
    applications = Application.query.order_by(Application.id.desc()).all()
    data = []

    for app in applications:
        user = User.query.get(app.user_id)
        if user:
            data.append({
                'user_id': user.id,
                'Name': user.name,
                'Email': user.email
            })
    return render_template("CompanyDashboard.html", data=data)

# test route
@app.route('/test')
def test():
    return "Connection Successful"

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
