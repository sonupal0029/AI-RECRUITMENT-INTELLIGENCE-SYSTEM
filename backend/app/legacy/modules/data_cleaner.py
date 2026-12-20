import re
import pandas as pd
import string

def clean_text(text):
    """Full cleaning pipeline for raw resume text."""
    if not text:
        return ""

    # Lowercase
    text = text.lower()

    # Remove URLs
    text = re.sub(r'http\S+|www\S+', '', text)

    # Remove email addresses (already extracted)
    text = re.sub(r'\S+@\S+', '', text)

    # Remove phone numbers
    text = re.sub(r'[\+\(]?[1-9][0-9 \-\(\)]{8,}[0-9]', '', text)

    # Remove special characters but keep letters, numbers, spaces
    text = re.sub(r'[^a-z0-9\s]', ' ', text)

    # Remove extra whitespace
    text = re.sub(r'\s+', ' ', text).strip()

    return text

def extract_experience_years(text):
    """Try to extract years of experience from text."""
    patterns = [
        r'(\d+)\+?\s*years?\s*of\s*experience',
        r'experience\s*of\s*(\d+)\+?\s*years?',
        r'(\d+)\+?\s*yrs?\s*exp',
    ]
    for pattern in patterns:
        match = re.search(pattern, text.lower())
        if match:
            return int(match.group(1))
    return 0  # Default if not found

def extract_education_level(text):
    """Detect highest education level from text."""
    text_lower = text.lower()
    if any(w in text_lower for w in ['phd', 'ph.d', 'doctorate']):
        return 'PhD'
    elif any(w in text_lower for w in ['m.tech', 'mtech', 'm.e', 'mba', 'msc', 'm.sc', 'pgdba', 'pgdm']):
        return 'PG'
    elif any(w in text_lower for w in ['b.tech', 'btech', 'b.e', 'bca', 'bsc', 'b.sc', 'bachelor']):
        return 'UG'
    elif any(w in text_lower for w in ['diploma', 'polytechnic']):
        return 'Diploma'
    return 'Unknown'

def clean_resume_data(resumes):
    """Apply cleaning to all loaded resumes."""
    cleaned = []
    for r in resumes:
        cleaned_text = clean_text(r["raw_text"])
        cleaned.append({
            "filename": r["filename"],
            "raw_text": r["raw_text"],
            "cleaned_text": cleaned_text,
            "email": r.get("email"),
            "phone": r.get("phone"),
            "experience_years": extract_experience_years(r["raw_text"]),
            "education_level": extract_education_level(r["raw_text"])
        })
    return cleaned

# TEST
if __name__ == "__main__":
    sample = [{"filename": "test.pdf", "raw_text": "B.Tech in CSE. 3 years of experience in Python and Spark.", "email": None, "phone": None}]
    result = clean_resume_data(sample)
    print(result[0])
