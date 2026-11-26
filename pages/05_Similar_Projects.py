"""
PROJECTIQ - Similar Project Intelligence Page
"""

import streamlit as st

from config import APP_NAME
from db.database import init_db
from engine.differentiation import compute_differentiation
from engine.similarity import find_similar_projects
from services.project_data import get_latest_version_dict, get_project_dict
from ui_helpers import inject_global_styles, render_header

st.set_page_config(page_title=f"Similar Projects | {APP_NAME}", page_icon="🔍", layout="wide")
inject_global_styles()
init_db()

project_id = st.session_state.get("active_project_id")
if not project_id:
    st.warning("No project selected. Choose one from **My Projects** first.", icon="⚠️")
    st.page_link("pages/02_My_Projects.py", label="Go to My Projects →", icon="📁")
    st.stop()

project = get_project_dict(project_id)
version = get_latest_version_dict(project_id)
if project is None or version is None:
    st.error("This project's analysis could not be found.")
    st.stop()

render_header(f"Similar Project Intelligence — {project['name']}")
st.caption(
    "Matches are estimated from your project's name, README purpose, domain, and detected "
    "features against a curated comparison set. No project is ever claimed to be completely unique."
)

dna = version.get("project_dna") or {}
features = version.get("features") or []
feature_names = [feature["feature"] for feature in features if feature.get("feature")]
technologies = version.get("technologies") or {}
technology_names = (
    technologies.get("frameworks", []) + technologies.get("libraries", [])
)
similar_projects = find_similar_projects(
    project["name"],
    dna.get("domain", ""),
    feature_names,
    project_description=dna.get("main_purpose", ""),
)
diff = compute_differentiation(similar_projects, feature_names, technology_names)

st.markdown("### Differentiation Profile")
d1, d2, d3, d4 = st.columns(4)
with d1:
    st.metric("Common Features", f"{diff['common_features_percent']}%")
with d2:
    st.metric("Differentiating Features", f"{diff['differentiating_features_percent']}%")
with d3:
    st.metric("Technology Combination", f"{diff['technology_combination_percent']}%")
with d4:
    st.metric("Overall Differentiation", f"{diff['overall_differentiation']}/100")
st.markdown(f'<div class="piq-card">{diff["explanation"]}</div>', unsafe_allow_html=True)

st.write("")
st.markdown("### Closest Comparable Project Concepts")

for proj in similar_projects:
    st.markdown('<div class="piq-card">', unsafe_allow_html=True)
    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown(f"**{proj['name']}** — *{proj['domain']}*")
        st.markdown(f'<span class="piq-muted">{proj["description"]}</span>', unsafe_allow_html=True)
        reasons = proj.get("match_reasons", [])
        st.caption("Matched by: " + ", ".join(reasons) if reasons else "Closest available concept")
    with col2:
        st.progress(proj["similarity_percent"] / 100, text=f"{proj['similarity_percent']}% similar")

    ccol1, ccol2, ccol3 = st.columns(3)
    with ccol1:
        st.markdown("**Common Features**")
        st.markdown(", ".join(proj["common_features"]) or "None")
    with ccol2:
        st.markdown("**Your Differentiators**")
        st.markdown(", ".join(proj["differentiating_features"]) or "None")
    with ccol3:
        st.markdown("**Potential Features to Consider**")
        st.markdown(", ".join(proj["potentially_missing_features"]) or "None")
    st.markdown('</div>', unsafe_allow_html=True)
