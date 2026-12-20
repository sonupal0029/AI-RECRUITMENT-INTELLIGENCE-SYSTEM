import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import TECHNICAL_SKILLS, SKILL_SCORE_PER_MATCH, EXPERIENCE_SCORE_PER_YEAR, MAX_EXPERIENCE_SCORE

# Job description skill weights (customize per job posting)
JOB_SKILL_WEIGHTS = {
    "python": 20,
    "spark": 25,
    "pyspark": 25,
    "sql": 15,
    "mongodb": 15,
    "hadoop": 20,
    "machine learning": 20,
    "nlp": 15,
    "pandas": 10,
    "kafka": 15,
    "aws": 15,
    "git": 5
}

EDUCATION_SCORE = {
    "PhD": 30,
    "PG": 25,
    "UG": 15,
    "Diploma": 10,
    "Unknown": 5
}

def calculate_score(resume, job_skills=None):
    """Calculate total score for a single candidate."""
    score = 0
    breakdown = {}

    # 1. Skill score (based on job weights)
    skill_score = 0
    matched_skills = []
    weights = job_skills or JOB_SKILL_WEIGHTS

    for skill in resume.get("skills", []):
        if skill in weights:
            skill_score += weights[skill]
            matched_skills.append(skill)
        else:
            skill_score += SKILL_SCORE_PER_MATCH  # generic score for extra skills

    breakdown["skill_score"] = skill_score
    breakdown["matched_skills"] = matched_skills
    score += skill_score

    # 2. Experience score
    exp_years = resume.get("experience_years", 0)
    exp_score = min(exp_years * EXPERIENCE_SCORE_PER_YEAR, MAX_EXPERIENCE_SCORE)
    breakdown["experience_score"] = exp_score
    score += exp_score

    # 3. Education score
    edu = resume.get("education_level", "Unknown")
    edu_score = EDUCATION_SCORE.get(edu, 5)
    breakdown["education_score"] = edu_score
    score += edu_score

    return {
        **resume,
        "total_score": score,
        "score_breakdown": breakdown
    }

def rank_candidates(resumes, job_skills=None):
    """Score and rank all candidates."""
    scored = [calculate_score(r, job_skills) for r in resumes]
    ranked = sorted(scored, key=lambda x: x["total_score"], reverse=True)

    print("\n=== CANDIDATE RANKINGS ===")
    for i, c in enumerate(ranked, 1):
        print(f"  Rank {i}: {c.get('name','?')} | Score: {c['total_score']} "
              f"| Skills: {len(c.get('skills',[]))} | Exp: {c.get('experience_years',0)} yrs")

    return ranked

# TEST
if __name__ == "__main__":
    sample = [
        {"name": "Rahul", "skills": ["python", "spark", "sql", "mongodb"], "experience_years": 3, "education_level": "UG"},
        {"name": "Priya", "skills": ["python", "machine learning", "pandas", "aws"], "experience_years": 5, "education_level": "PG"},
        {"name": "Arjun", "skills": ["sql", "tableau"], "experience_years": 1, "education_level": "UG"},
    ]
    ranked = rank_candidates(sample)

