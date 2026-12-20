import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import spacy
from config import TECHNICAL_SKILLS

nlp = spacy.load("en_core_web_sm")

def extract_skills(text):
    """Match known technical skills from cleaned resume text."""
    text_lower = text.lower()
    found_skills = []
    for skill in TECHNICAL_SKILLS:
        # Match whole word only (avoid partial matches like 'r' in 'learn')
        if len(skill) <= 2:
            if f' {skill} ' in f' {text_lower} ':
                found_skills.append(skill)
        else:
            if skill in text_lower:
                found_skills.append(skill)
    return list(set(found_skills))  # deduplicate

def extract_name(text):
    """Use spaCy NER to extract person name."""
    doc = nlp(text[:500])  # Check only first 500 chars for efficiency
    for ent in doc.ents:
        if ent.label_ == "PERSON":
            return ent.text
    # Fallback: assume first line is the name
    first_line = text.strip().split('\n')[0]
    return first_line[:50] if first_line else "Unknown"

def extract_organizations(text):
    """Extract company/organization names using NER."""
    doc = nlp(text[:2000])
    orgs = [ent.text for ent in doc.ents if ent.label_ == "ORG"]
    return list(set(orgs))

def process_resumes_nlp(cleaned_resumes):
    """Add NLP features to each resume dict."""
    processed = []
    for r in cleaned_resumes:
        skills = extract_skills(r["cleaned_text"])
        name = extract_name(r["raw_text"])
        orgs = extract_organizations(r["raw_text"])
        processed.append({
            **r,
            "name": name,
            "skills": skills,
            "skill_count": len(skills),
            "organizations": orgs
        })
        print(f"  [✓] NLP done: {r['filename']} | Skills: {skills}")
    return processed

# TEST
if __name__ == "__main__":
    sample = [{
        "filename": "test.pdf",
        "raw_text": "Rahul Sharma\nB.Tech CSE. 3 years experience in Python, Spark, MongoDB, SQL.",
        "cleaned_text": "rahul sharma btech cse 3 years experience in python spark mongodb sql",
        "email": None, "phone": None, "experience_years": 3, "education_level": "UG"
    }]
    result = process_resumes_nlp(sample)
    print(result[0])
