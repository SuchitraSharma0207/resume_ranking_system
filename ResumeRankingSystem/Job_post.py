# Job_post.py
from flask import Blueprint, render_template, request, url_for, redirect, session, jsonify, current_app
from werkzeug.utils import secure_filename
import os, fitz, docx2txt, io
from database import db
from models import Job, Application, Resume, User
from datetime import datetime
from Matching import Matching  # updated matching function
from sqlalchemy import desc

job_post = Blueprint("job_post", __name__, static_folder="static", template_folder="templates")

# relative folder under package static
UPLOAD_FOLDER = os.path.join('static', 'Job_Description')

ALLOWED = {'docx', 'pdf'}

def allowed_extension(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED

def extract_data(file_path, ext):
    text = ""
    if ext == "docx":
        temp = docx2txt.process(file_path)
        lines = [line.replace('\t', ' ') for line in temp.split('\n') if line]
        text = ' '.join(lines)
    elif ext == "pdf":
        for page in fitz.open(file_path):
            text += page.get_text()
        text = " ".join(text.split('\n'))
    return text

# -------------------- ROUTES ---------------------

@job_post.route("/")
def home():
    return "<h1>Job Posting System Working</h1>"

@job_post.route("/post_job")
def post_job():
    jobs = Job.query.order_by(Job.created_at.desc()).all()
    if not jobs:
        return render_template("job_post.html", errorMsg="No jobs found")

    job_list = []
    for job in jobs:
        job_list.append({
            "job_id": job.id,
            "Job_Profile": job.profile,
            "CompanyName": job.company,
            "CreatedAt": job.created_at,
            "Job_description_file_name": job.file_name,
            "LastDate": job.last_date,
            "Salary": job.salary
        })

    return render_template("job_post.html", len=len(job_list), data=job_list)

@job_post.route('/add_job', methods=['POST'])
def add_job():
    try:
        job_profile = request.form.get('job_profile') or request.form.get('jp')
        company = request.form.get('company')
        last_date = request.form.get('last_date')
        salary = request.form.get('salary')
        file = request.files.get('jd')

        if not job_profile or not company or not file:
            return render_template("job_post.html", errorMsg="Missing form data")

        filename = secure_filename(file.filename)
        if not allowed_extension(filename):
            return render_template("job_post.html", errorMsg="Invalid file type")

        # save to a temp folder so we can extract text
        os.makedirs(UPLOAD_FOLDER, exist_ok=True)
        temp_path = os.path.join(UPLOAD_FOLDER, filename)
        file.save(temp_path)

        ext = filename.rsplit('.', 1)[1].lower()
        text_data = extract_data(temp_path, ext)

        # read binary for DB
        with open(temp_path, "rb") as f:
            binary_data = f.read()

        # create DB entry (file_name and path will be updated after we have id)
        new_job = Job(
            profile=job_profile,
            description=text_data,
            company=company,
            last_date=last_date,
            created_at=datetime.now(),
            file_name=None,
            file_data=binary_data,
            salary=salary
        )
        db.session.add(new_job)
        db.session.commit()  # will populate new_job.id

        # create permanent folder with job id and save file
        job_dir = os.path.join(job_post.root_path, 'static', 'Job_Description', str(new_job.id))
        os.makedirs(job_dir, exist_ok=True)
        dest_path = os.path.join(job_dir, filename)
        with open(dest_path, 'wb') as f:
            f.write(binary_data)

        # store relative path (used in templates with url_for('static', filename=...))
        new_job.file_name = filename
        new_job.file_path = f"Job_Description/{new_job.id}/{filename}"
        db.session.commit()

        # remove temporary file if it's different from dest
        try:
            if os.path.exists(temp_path) and os.path.abspath(temp_path) != os.path.abspath(dest_path):
                os.remove(temp_path)
        except Exception:
            pass

        # keep legacy behaviour: redirect to post_job page so user sees updated listing
        return redirect(url_for('job_post.post_job'))

    except Exception as e:
        current_app.logger.exception("Exception occurred while adding job")
        return render_template("job_post.html", errorMsg="Error occurred while posting job")

@job_post.route("/show_job")
def show_jobs():
    jobs = Job.query.order_by(Job.created_at.desc()).all()
    job_list = []
    for job in jobs:
        job_list.append({
            'job_id': job.id,
            'profile': job.profile,
            'company': job.company,
            'last_date': job.last_date,
            'salary': job.salary,
            'Job_description_file_name': f"Job_Description/{job.id}/{job.file_name}" if job.file_name else None

    return render_template('All_jobs.html', data=job_list)

@job_post.route("/apply_job", methods=["POST"])
def apply_job():
    job_id_raw = request.form.get('job_id')
    if not job_id_raw:
        return jsonify({"StatusCode": 400, "Message": "job_id required"})

    try:
        job_id = int(job_id_raw)
    except Exception:
        return jsonify({"StatusCode": 400, "Message": "Invalid job_id"})

    # ensure logged in
    if 'user_id' not in session:
        return jsonify({"StatusCode": 401, "Message": "Login required"})

    user_id = int(session['user_id'])

    # compute matching passing both ids
    try:
        match_percentage = Matching(job_id, user_id)
    except Exception as e:
        current_app.logger.exception("Matching failed")
        match_percentage = 0

    application = Application(
        job_id=job_id,
        user_id=user_id,
        user_name=session.get('user_name'),
        match_percent=match_percentage
    )

    try:
        db.session.add(application)
        db.session.commit()
        return jsonify({"StatusCode": 200, "Message": "Applied Successfully"})
    except Exception as e:
        current_app.logger.exception("Application Error")
        db.session.rollback()
        return jsonify({"StatusCode": 400, "Message": "Problem in Applying"})

@job_post.route("/view_applied_candidates", methods=["POST", "GET"])
def view_applied_candidates():
    job_id_raw = request.form.get('job_id')
    if not job_id_raw:
        return jsonify({"StatusCode": 400, "Message": "Job id required"})

    try:
        job_id = int(job_id_raw)
    except Exception:
        return jsonify({"StatusCode": 400, "Message": "Invalid job id"})

    try:
        applications = Application.query.filter_by(job_id=job_id).order_by(Application.match_percent.desc()).all()
        if not applications:
            return jsonify({"StatusCode": 400, "Message": "No Applications Found"})

        result = {0: len(applications), 1: 200}
        for i, app in enumerate(applications):
            result[i + 2] = {"Name": app.user_name, "Match": app.match_percent}
        return jsonify(result)
    except Exception as e:
        current_app.logger.exception("Error fetching candidates")
        return jsonify({"StatusCode": 500, "Message": "Internal Error"})
