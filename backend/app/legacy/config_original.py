import os
from dotenv import load_dotenv

load_dotenv()

# MongoDB
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = "recruitment_db"
MONGO_COLLECTION = "resumes"

# PostgreSQL
PG_HOST = "localhost"
PG_PORT = 5432
PG_DB = "recruitment_db"
PG_USER = "rec_user"
PG_PASSWORD = os.getenv("PG_PASSWORD", "")  # REDACTED in migration; original hard-coded value removed

# File paths
RESUME_DIR = "data/resumes/"

# Skill keywords
TECHNICAL_SKILLS = [
    "python", "java", "sql", "spark", "pyspark", "hadoop", "hive",
    "mongodb", "postgresql", "mysql", "pandas", "numpy", "scikit-learn",
    "tensorflow", "keras", "nlp", "machine learning", "deep learning",
    "docker", "kubernetes", "aws", "azure", "git", "linux",
    "spacy", "nltk", "flask", "django", "fastapi", "kafka",
    "scala", "r", "tableau", "power bi", "excel", "data warehouse"
]

# Scoring weights
SKILL_SCORE_PER_MATCH = 5
EXPERIENCE_SCORE_PER_YEAR = 10
MAX_EXPERIENCE_SCORE = 50
