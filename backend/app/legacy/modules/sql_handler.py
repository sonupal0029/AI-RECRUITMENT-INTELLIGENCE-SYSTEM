import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2
import json
from datetime import datetime
from config import PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD

def get_connection():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, database=PG_DB,
        user=PG_USER, password=PG_PASSWORD
    )

def create_tables():
    """Create analytics tables if they don't exist."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS candidate_rank (
            id SERIAL PRIMARY KEY,
            filename VARCHAR(255),
            name VARCHAR(255),
            email VARCHAR(255),
            skills TEXT,
            skill_count INT,
            experience_years INT,
            education_level VARCHAR(50),
            total_score FLOAT,
            rank_position INT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS skill_analysis (
            id SERIAL PRIMARY KEY,
            skill_name VARCHAR(100),
            frequency INT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS top_skills (
            id SERIAL PRIMARY KEY,
            skill_name VARCHAR(100) UNIQUE,
            total_candidates INT,
            avg_experience FLOAT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    conn.commit()
    cursor.close()
    conn.close()
    print("  [✓] PostgreSQL tables created/verified")

def insert_rankings(ranked_candidates):
    """Insert ranked candidates into PostgreSQL."""
    conn = get_connection()
    cursor = conn.cursor()

    # Clear old data for fresh run
    cursor.execute("DELETE FROM candidate_rank;")

    for rank, c in enumerate(ranked_candidates, 1):
        cursor.execute("""
            INSERT INTO candidate_rank
            (filename, name, email, skills, skill_count, experience_years, education_level, total_score, rank_position)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            c.get("filename"), c.get("name"), c.get("email"),
            json.dumps(c.get("skills", [])),
            c.get("skill_count", 0),
            c.get("experience_years", 0),
            c.get("education_level"),
            c.get("total_score"),
            rank
        ))

    conn.commit()
    cursor.close()
    conn.close()
    print(f"  [✓] {len(ranked_candidates)} rankings stored in PostgreSQL")

def insert_skill_frequency(skill_freq_dict):
    """Insert skill frequency data."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM skill_analysis;")
    for skill, freq in skill_freq_dict.items():
        cursor.execute(
            "INSERT INTO skill_analysis (skill_name, frequency) VALUES (%s, %s)",
            (skill, freq)
        )
    conn.commit()
    cursor.close()
    conn.close()
    print(f"  [✓] {len(skill_freq_dict)} skills stored in skill_analysis")

def fetch_rankings():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM candidate_rank ORDER BY rank_position;")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def fetch_top_skills(limit=10):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT skill_name, frequency FROM skill_analysis ORDER BY frequency DESC LIMIT %s;", (limit,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows
