# Matching.py
import spacy
import fitz
import io
from models import Resume, Job
from database import db
from MediaWiki import get_search_results

# Load Spacy JD Model
print("Loading JD Parser model...")
jd_model = spacy.load("en_core_web_sm")
print("JD Parser model loaded")

def Matching(job_id, user_id):
    """
    Calculate matching percentage between a Job (job_id)
    and a User's resume (user_id).
    """

    # --- Fetch job description ---
    job = Job.query.filter_by(id=job_id).first()
    if not job or not job.file_data:
        return 0.0

    try:
        with io.BytesIO(job.file_data) as data:
            doc = fitz.open(stream=data)
            text_of_jd = " ".join([page.get_text() for page in doc])
    except Exception:
        # fallback: maybe job.description already contains text
        text_of_jd = job.description or ""

    # Parse JD
    doc_jd = jd_model(text_of_jd)
    dic_jd = {}
    for ent in doc_jd.ents:
        dic_jd.setdefault(ent.label_, []).append(ent.text)

    # --- Fetch resume ---
    resume = Resume.query.filter_by(user_id=user_id).first()
    if not resume:
        return 0.0

    resume_workedAs = resume.worked_as or []
    resume_experience_list = resume.experience or []
    resume_skills = resume.skills or []

    # Convert candidate experience to float years
    resume_experience = []
    for p in resume_experience_list:
        parts = p.split()
        try:
            year = int(parts[0])
            if "month" in p.lower():
                # crude handling if "2 years 3 months"
                if len(parts) >= 3 and parts[2].isdigit():
                    year += int(parts[2]) / 12
        except Exception:
            year = 0
        resume_experience.append(round(year, 2))

    job_description_skills = dic_jd.get('SKILLS', []) or []
    jd_experience_list = dic_jd.get('EXPERIENCE', []) or []
    jd_experience = []
    for p in jd_experience_list:
        parts = p.split()
        try:
            year = int(parts[0])
            if "month" in p.lower():
                if len(parts) >= 3 and parts[2].isdigit():
                    year += int(parts[2]) / 12
        except Exception:
            year = 0
        jd_experience.append(round(year, 2))

    jd_post = [j.lower() for j in dic_jd.get('JOBPOST', [])] if dic_jd.get('JOBPOST') else []

    # --- Compare JOBPOST + EXPERIENCE ---
    experience_similarity = 0.0
    jdpost_similarity = 0.0

    if resume_workedAs and jd_post:
        resume_workedAs_norm = [r.lower() for r in resume_workedAs]
        match_index = -1
        for i, item in enumerate(resume_workedAs_norm):
            if item in jd_post:
                match_index = i
                if resume_experience and jd_experience:
                    diff = jd_experience[0] - resume_experience[min(i, len(resume_experience)-1)]
                    if diff <= 0:
                        experience_similarity = 1.0
                    elif 0 < diff <= 1:
                        experience_similarity = 0.7
                    else:
                        experience_similarity = 0.0
                break

        jdpost_similarity = 1.0 if match_index >= 0 else 0.0

    jdpost_similarity *= 0.3
    experience_similarity *= 0.2

    # --- Compare SKILLS ---
    matched_skill_count = 0
    normalized_resume_skills = []

    for skill in (resume_skills or []):
        search_query = f"{skill} in technology"
        results = get_search_results(search_query)
        if results:
            normalized_resume_skills.append(results.lower())

    if job_description_skills:
        for skill in job_description_skills:
            for resume_skill in normalized_resume_skills:
                if skill.lower() in resume_skill:
                    matched_skill_count += 1
                    break
        if len(job_description_skills) > 0:
            skills_similarity = (matched_skill_count / len(job_description_skills)) * 0.5
        else:
            skills_similarity = 0.0
    else:
        skills_similarity = 0.0

    total_match = round((jdpost_similarity + experience_similarity + skills_similarity) * 100, 2)
    print(f"[MATCHING] Job {job_id} - User {user_id} => {total_match}%")
    return total_match
