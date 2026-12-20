import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


from pymongo import MongoClient
from datetime import datetime
from config import MONGO_URI, MONGO_DB, MONGO_COLLECTION

def get_collection():
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]
    return db[MONGO_COLLECTION]

def insert_resumes(resumes):
    """Insert all processed resumes into MongoDB."""
    collection = get_collection()
    count = 0
    for resume in resumes:
        # Add timestamp
        resume["inserted_at"] = datetime.utcnow()
        # Upsert: avoid duplicates based on filename
        collection.update_one(
            {"filename": resume["filename"]},
            {"$set": resume},
            upsert=True
        )
        count += 1
    print(f"  [✓] {count} resumes stored/updated in MongoDB")
    return count

def fetch_all_resumes():
    """Fetch all resumes from MongoDB."""
    collection = get_collection()
    return list(collection.find({}, {"_id": 0}))  # Exclude MongoDB _id

def fetch_resume_by_name(name):
    collection = get_collection()
    return collection.find_one({"name": {"$regex": name, "$options": "i"}}, {"_id": 0})

def clear_all_resumes():
    collection = get_collection()
    collection.delete_many({})
    print("  [✓] MongoDB cleared")

# TEST
if __name__ == "__main__":
    sample = [{
        "filename": "rahul.pdf",
        "name": "Rahul Sharma",
        "skills": ["python", "spark", "mongodb"],
        "experience_years": 3,
        "education_level": "UG"
    }]
    insert_resumes(sample)
    all_resumes = fetch_all_resumes()
    print(f"Total in MongoDB: {len(all_resumes)}")
    print(all_resumes[0])
