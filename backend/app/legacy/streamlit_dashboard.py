import streamlit as st
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import json
import shutil
from modules.sql_handler import fetch_rankings, fetch_top_skills

# ── Pipeline imports (used by sidebar uploader) ────────────────
from modules.pdf_extractor import load_all_resumes
from modules.data_cleaner import clean_resume_data
from modules.nlp_processor import process_resumes_nlp
from modules.mongo_handler import insert_resumes
from modules.spark_analyzer import create_spark_session, load_from_mongo_to_spark, analyze_skills
from modules.candidate_ranker import rank_candidates
from modules.sql_handler import create_tables, insert_rankings, insert_skill_frequency

TEMP_DIR = "temp_resumes"

st.set_page_config(
    page_title="AI Recruitment Intelligence System",
    page_icon="🎯",
    layout="wide"
)

st.title("🎯 AI Recruitment Intelligence System")
st.markdown("*Devloped by Maulik Dhaduk*")
st.markdown("---")

# ── Sidebar: Upload Resumes & Run Pipeline ─────────────────────
st.sidebar.header("📂 Upload Resumes")
uploaded_files = st.sidebar.file_uploader(
    "Upload PDF Resumes",
    type=["pdf"],
    accept_multiple_files=True
)

if uploaded_files and st.sidebar.button("▶ Run Pipeline"):
    # Clear previous batch and save new uploads to temp folder
    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
    os.makedirs(TEMP_DIR)

    for file in uploaded_files:
        with open(os.path.join(TEMP_DIR, file.name), "wb") as f:
            f.write(file.getbuffer())

    st.sidebar.info("⏳ Spark takes ~15s to start — please wait...")

    with st.spinner("Running pipeline on uploaded resumes..."):
        resumes   = load_all_resumes(TEMP_DIR)
        cleaned   = clean_resume_data(resumes)
        processed = process_resumes_nlp(cleaned)
        insert_resumes(processed)

        spark, df         = load_from_mongo_to_spark(processed)
        _, top_skills     = analyze_skills(spark, df)
        skill_freq        = {row["skill"]: row["frequency"] for row in top_skills.collect()}
        spark.stop()

        ranked = rank_candidates(processed)
        create_tables()
        insert_rankings(ranked)
        insert_skill_frequency(skill_freq)

    st.sidebar.success(f"✅ {len(uploaded_files)} resume(s) processed!")
    st.rerun()   # refresh dashboard with new results

# ── Load data ──────────────────────────────────────────────────
rankings_data = fetch_rankings()
skills_data   = fetch_top_skills(limit=20)

if not rankings_data:
    st.warning("No data found. Run `python main.py` first.")
    st.stop()

df_rank = pd.DataFrame(rankings_data, columns=[
    "ID", "Filename", "Name", "Email", "Skills",
    "Skill Count", "Experience (yrs)", "Education",
    "Total Score", "Rank", "Created At"
])
df_rank["Skills List"] = df_rank["Skills"].apply(
    lambda x: json.loads(x) if x else []
)
df_rank["Skills"] = df_rank["Skills List"].apply(lambda x: ", ".join(x))
df_rank["Experience (yrs)"] = pd.to_numeric(df_rank["Experience (yrs)"], errors="coerce").fillna(0).astype(int)
df_rank["Total Score"]      = pd.to_numeric(df_rank["Total Score"], errors="coerce").fillna(0)

# ── Section 1: Summary metrics ─────────────────────────────────
st.header("📊 Summary")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Candidates",   len(df_rank))
c2.metric("Avg Score",          f"{df_rank['Total Score'].mean():.0f}")
c3.metric("Avg Skills",         f"{df_rank['Skill Count'].mean():.1f}")
c4.metric("Avg Experience",     f"{df_rank['Experience (yrs)'].mean():.1f} yrs")

st.markdown("---")

# ── Section 2: Filters ─────────────────────────────────────────
st.header("🔍 Filter Candidates")

all_skills = sorted(set(s for lst in df_rank["Skills List"] for s in lst))

col_left, col_right = st.columns([2, 1])

with col_left:
    selected_skills = st.multiselect(
        "Required skills (candidate must have ALL selected skills)",
        options=all_skills,
        default=[],
        placeholder="Click to select skills..."
    )

with col_right:
    max_exp = int(df_rank["Experience (yrs)"].max()) or 10
    min_exp = st.slider(
        "Minimum experience (years)",
        min_value=0,
        max_value=max_exp,
        value=0,
        step=1
    )

# Apply filters
def candidate_matches(row):
    exp_ok   = row["Experience (yrs)"] >= min_exp
    skill_ok = all(s in row["Skills List"] for s in selected_skills)
    return exp_ok and skill_ok

df_rank["Matches"] = df_rank.apply(candidate_matches, axis=1)
df_filtered = df_rank[df_rank["Matches"]].reset_index(drop=True)

# Live filter summary
total = len(df_rank)
matched = len(df_filtered)
if selected_skills or min_exp > 0:
    st.info(
        f"Showing **{matched}** of **{total}** candidates"
        + (f" with skills: `{'`, `'.join(selected_skills)}`" if selected_skills else "")
        + (f" and ≥ **{min_exp}** yr(s) experience" if min_exp > 0 else "")
    )

st.markdown("---")

# ── Section 3: Candidate Cards ────────────────────────────────
st.header("🏆 Candidate Rankings")

# Toggle between card view and table view
view_mode = st.radio("View as", ["Cards", "Table"], horizontal=True)

edu_colors = {"PG": "🟣", "UG": "🔵", "Diploma": "🟡", "Unknown": "⚪"}
medal      = {0: "🥇", 1: "🥈", 2: "🥉"}

if view_mode == "Cards":
    # Show 2 cards per row
    cols_per_row = 2
    rows = [df_rank.iloc[i:i+cols_per_row] for i in range(0, len(df_rank), cols_per_row)]

    for row_df in rows:
        cols = st.columns(cols_per_row)
        for col_idx, (_, cand) in enumerate(row_df.iterrows()):
            is_match  = cand["Matches"]
            card_rank = int(cand["Rank"]) - 1  # 0-indexed for medal dict

            with cols[col_idx]:
                # Card border colour: green if match, grey if dimmed
                border_color = "#1D9E75" if is_match else "#B4B2A9"
                opacity      = "1.0"     if is_match else "0.45"

                st.markdown(
                    f"""<div style="border:1.5px solid {border_color};border-radius:12px;
                        padding:14px;opacity:{opacity};margin-bottom:4px">""",
                    unsafe_allow_html=True
                )

                # Header row
                medal_str = medal.get(card_rank, "")
                edu_dot   = edu_colors.get(cand["Education"], "⚪")
                st.markdown(
                    f"**{medal_str} {cand['Name']}** &nbsp; {edu_dot} `{cand['Education']}`",
                    unsafe_allow_html=True
                )
                st.caption(f"✉ {cand['Email']}")

                # Score bar
                score_pct = min(int(cand["Total Score"] / 200 * 100), 100)
                st.progress(score_pct / 100,
                            text=f"Score: {int(cand['Total Score'])} / 200  ({score_pct}%)")

                # Mini metrics
                m1, m2, m3 = st.columns(3)
                m1.metric("Skills",  cand["Skill Count"])
                m2.metric("Exp",     f"{cand['Experience (yrs)']} yr")
                m3.metric("Rank",    f"#{int(cand['Rank'])}")

                # Skill badges with match highlight
                skill_html = ""
                for s in cand["Skills List"]:
                    if s in selected_skills:
                        skill_html += (
                            f'<span style="background:#EAF3DE;color:#27500A;'
                            f'padding:2px 8px;border-radius:999px;font-size:11px;'
                            f'margin:2px;display:inline-block">✓ {s}</span>'
                        )
                    else:
                        skill_html += (
                            f'<span style="background:#E6F1FB;color:#0C447C;'
                            f'padding:2px 8px;border-radius:999px;font-size:11px;'
                            f'margin:2px;display:inline-block">{s}</span>'
                        )
                st.markdown(skill_html, unsafe_allow_html=True)

                # Matched skills callout
                if selected_skills:
                    matched_s = [s for s in selected_skills if s in cand["Skills List"]]
                    missing_s = [s for s in selected_skills if s not in cand["Skills List"]]
                    if matched_s:
                        st.success(f"Matches {len(matched_s)}/{len(selected_skills)} required: {', '.join(matched_s)}")
                    if missing_s:
                        st.error(f"Missing: {', '.join(missing_s)}")

                st.markdown("</div>", unsafe_allow_html=True)

else:
    # Table view
    df_display = df_rank[["Rank","Name","Total Score","Skill Count",
                           "Experience (yrs)","Education","Skills","Email","Matches"]]
    st.dataframe(
        df_display.style.apply(
            lambda row: ["background-color: #EAF3DE" if row["Matches"] else
                         "opacity: 0.4" for _ in row],
            axis=1
        ),
        use_container_width=True
    )

st.markdown("---")

# ── Section 4: Charts ─────────────────────────────────────────
st.header("📈 Analytics")

tab1, tab2, tab3 = st.tabs(["Score Comparison", "Top Skills", "Experience vs Score"])

with tab1:
    fig_bar = px.bar(
        df_rank.sort_values("Total Score", ascending=True),
        x="Total Score", y="Name", orientation="h",
        color="Matches",
        color_discrete_map={True: "#1D9E75", False: "#B4B2A9"},
        title="Candidate Scores (green = matches current filter)",
        text="Total Score"
    )
    fig_bar.update_traces(textposition="outside")
    fig_bar.update_layout(showlegend=False, height=max(300, len(df_rank)*40))
    st.plotly_chart(fig_bar, use_container_width=True)

with tab2:
    if skills_data:
        df_skills = pd.DataFrame(skills_data, columns=["Skill", "Frequency"])
        fig_skill = px.bar(
            df_skills, x="Skill", y="Frequency",
            color="Frequency", color_continuous_scale="Blues",
            title="Most common skills across all resumes"
        )
        st.plotly_chart(fig_skill, use_container_width=True)

with tab3:
    fig_sc = px.scatter(
        df_rank, x="Experience (yrs)", y="Total Score",
        hover_name="Name", color="Education", size="Skill Count",
        symbol="Matches",
        title="Experience vs Score (shape = matches filter)",
        color_discrete_sequence=px.colors.qualitative.Set2
    )
    st.plotly_chart(fig_sc, use_container_width=True)
