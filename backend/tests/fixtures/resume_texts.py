"""SYNTHETIC resume texts in deliberately different layouts. All people/companies are fictional
(example.test is a reserved domain)."""

from datetime import date

TODAY = date(2026, 12, 17)

# 1. Conventional layout -------------------------------------------------------------------------
STANDARD = """Jane Testwell
Pune, Maharashtra | jane.testwell@example.test | +91 98765 43210 | linkedin.com/in/jane-testwell

SUMMARY
Data engineer with 6+ years of experience building pipelines.

SKILLS
Python, SQL, MySQL, Java, JavaScript, C++, C#, .NET, Node.js, R, Git, GitHub, Apache Spark, Docker
Soft skills: Communication, Leadership

EXPERIENCE
Senior Data Engineer | Acme Analytics Pvt Ltd | Jan 2021 - Present
• Built Spark pipelines on AWS
Data Engineer, Beta Systems (Mumbai)            06/2018 - 12/2020
- Wrote ETL in Python and SQL

EDUCATION
B.Tech in Computer Science, Example Institute of Technology, 2014 - 2018

CERTIFICATIONS
AWS Certified Developer - Associate

PROJECTS
Resume Ranker
- Built with FastAPI, spaCy and MongoDB

LANGUAGES
English (Fluent), Hindi, Python
"""
STANDARD_EXPECT = dict(
    name="Jane Testwell",
    email="jane.testwell@example.test",
    phone="+919876543210",
    location="Pune, Maharashtra",
    skills={
        "python",
        "sql",
        "mysql",
        "java",
        "javascript",
        "c++",
        "c#",
        ".net",
        "node.js",
        "r",
        "git",
        "spark",
        "docker",
    },
    not_skills={"github"},  # GitHub is not Git; "pyspark"/"scala" were never written
    n_jobs=2,
    highest="bachelors",
    languages=["English", "Hindi"],
    months=103,  # Jun 2018 -> 17 Dec 2026 (back-to-back jobs merge) = 102.5
)

# 2. ALL-CAPS headings, DOCX-style table output, no bullets ---------------------------------------
CAPS_TABLE = """RAHUL VERMAFAKE
rahul.v@example.test
Mobile: 9123456780

PROFESSIONAL EXPERIENCE
Employer | Gamma Retail Ltd
Role | Business Analyst
Period | 2017 - 2020
Employer | Delta Finserv
Role | Senior Business Analyst
Period | 2020 - 2023

TECHNICAL SKILLS
SQL | Tableau | Power BI | Excel | Agile

ACADEMIC QUALIFICATIONS
MBA, Sample Business School, 2016
B.Com, Sample College of Commerce, 2014
"""

# 3. No section headings at all (free-form) ------------------------------------------------------
FREEFORM = """Priya Samplestein
priya.s@example.test
I am a backend developer. I work with Python and Django and PostgreSQL daily and have deployed services with Docker.
Software Developer, Omega Labs, March 2019 - August 2022
"""

# 4. Minimal: almost nothing ---------------------------------------------------------------------
MINIMAL = """Arjun Nobody
Looking for opportunities in software.
"""

# 5. Fresher with overlapping internships and a future end date ----------------------------------
FRESHER = """Meera Fakename
meera.f@example.test | +1 (415) 555-0100

EDUCATION
Bachelor of Science in Statistics - Sample State University (2022 - 2026)

INTERNSHIPS
Data Analyst Intern at Sigma Corp, Jun 2024 - Aug 2024
Research Intern at Sample State University, Jul 2024 - Dec 2027

SKILLS
Python, R, Excel, Go
"""

# 6. Skill look-alikes that must NOT match -------------------------------------------------------
LOOKALIKES = """Sam Lookalike
Experience with the Go-to-market team; went to market on time. Managed MySQL and Postgres databases.
I use GitHub daily. Worked on a rapid-response project in R&D. Learned Spring semester courses.
Skills: JavaScript, MySQL, GitHub
"""

CORPUS = {
    "standard": STANDARD,
    "caps_table": CAPS_TABLE,
    "freeform": FREEFORM,
    "minimal": MINIMAL,
    "fresher": FRESHER,
    "lookalikes": LOOKALIKES,
}
