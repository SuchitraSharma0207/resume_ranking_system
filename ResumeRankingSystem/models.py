from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from database import db

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)  # Integer auto-increment
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(100))  # optional if using OAuth
    google_id = db.Column(db.String(200))  # used for OAuth login

    resumes = db.relationship('Resume', backref='user', lazy=True)
    applications = db.relationship('Application', backref='user', lazy=True)

    def __repr__(self):
        return f"<User {self.name}>"

class Resume(db.Model):
    __tablename__ = 'resumes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # Integer FK

    name = db.Column(db.String(100))
    linkedin = db.Column(db.String(255))
    skills = db.Column(db.ARRAY(db.String))
    certifications = db.Column(db.ARRAY(db.String))
    worked_as = db.Column(db.ARRAY(db.String))
    experience = db.Column(db.ARRAY(db.String))
    resume_title = db.Column(db.String(255))
    resume_data = db.Column(db.Text)
    resume_annotated = db.Column(db.Text)
    appear = db.Column(db.Integer, default=0)

    def __repr__(self):
        return f"<Resume of {self.name}>"


class Job(db.Model):
    __tablename__ = 'jobs'

    id = db.Column(db.Integer, primary_key=True)
    profile = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    company = db.Column(db.String(100), nullable=False)
    salary = db.Column(db.String(100))
    last_date = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    file_name = db.Column(db.String(255))
    file_data = db.Column(db.LargeBinary)

    applications = db.relationship('Application', backref='job', lazy=True)

    def __repr__(self):
        return f"<Job {self.profile} at {self.company}>"

class Application(db.Model):
    __tablename__ = 'applications'

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(db.Integer, db.ForeignKey('jobs.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user_name = db.Column(db.String(100))
    match_percent = db.Column(db.Float)

    def __repr__(self):
        return f"<Application {self.user_name} -> Job {self.job_id}>"

class ResumeFetchedData(db.Model):
    __tablename__ = 'resume_fetched_data'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    file_name = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    def __repr__(self):
        return f"<ResumeFetchedData {self.id} - {self.file_name}>"

        