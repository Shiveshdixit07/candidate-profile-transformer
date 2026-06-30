import streamlit as st
import os
import json
import tempfile
from parsers import StructuredParser, UnstructuredParser, ResumeParser
from pipeline import TransformerPipeline
from projection import ProjectionLayer
from config import DEFAULT_CONFIG

st.set_page_config(page_title="Candidate Profile Transformer", layout="wide")
st.title("Multi-Source Candidate Profile Transformer")
st.markdown(
    "Merge **Recruiter CSV Export** (structured) with **Resume files** (unstructured) "
    "into a single canonical profile per candidate."
)


col_a, col_b = st.columns([1, 1])

with col_a:
    st.subheader("Group A — Structured Sources")
    st.caption("Recruiter CSV Export (required columns: name, email, phone, current_company, title)")
    csv_files = st.file_uploader(
        "Upload Recruiter CSV",
        accept_multiple_files=True,
        type=["csv"],
        key="csv_uploader",
    )
    

with col_b:
    st.subheader("Group B — Unstructured Sources")
    st.caption("Resume files: PDF or DOCX")
    resume_files = st.file_uploader(
        "Upload Resume Files",
        accept_multiple_files=True,
        type=["pdf", "docx"],
        key="resume_uploader",
    )
    

st.divider()

col_cfg, col_opts = st.columns([2, 1])
with col_cfg:
    st.subheader("Projection Configuration")
    config_text = st.text_area("config.json", value=DEFAULT_CONFIG, height=280)

with col_opts:
    st.subheader("Pipeline Options")
    confidence_threshold = st.slider(
        "Confidence Threshold",
        min_value=0.0,
        max_value=1.0,
        value=0.7,
        step=0.05,
        help="Values below this threshold are discarded (wrong-but-confident is worse than honestly-empty).",
    )

if st.button("Run Transformation Pipeline", type="primary"):
    has_structured = bool(csv_files)
    has_unstructured = bool(resume_files)

    if not has_structured:
        st.error("Upload at least one structured source (Recruiter CSV).")
        st.stop()
    if not has_unstructured:
        st.error("Upload at least one unstructured source (Resume PDF).")
        st.stop()

    try:
        config_data = json.loads(config_text)
    except json.JSONDecodeError as exc:
        st.error(f"Invalid JSON configuration: {exc}")
        st.stop()

    with st.spinner("Parsing sources, resolving entities, and projecting output..."):
        with tempfile.TemporaryDirectory() as temp_dir:
            all_uploads = []
            for group in (csv_files, resume_files):
                if group:
                    all_uploads.extend(group)

            for uploaded in all_uploads:
                path = os.path.join(temp_dir, uploaded.name)
                with open(path, "wb") as f:
                    f.write(uploaded.getbuffer())

            config_path = os.path.join(temp_dir, "config.json")
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)

            pipeline = TransformerPipeline(confidence_threshold=confidence_threshold)
            parse_log = []
            errors = []

            for filename in os.listdir(temp_dir):
                if filename == "config.json":
                    continue
                filepath = os.path.join(temp_dir, filename)
                ext = filename.lower().rsplit(".", 1)[-1]

                try:
                    if ext == "csv":
                        records = StructuredParser.parse_csv(filepath)
                        for record in records:
                            pipeline.ingest_record(record)
                        parse_log.append(f"CSV: {filename} → {len(records)} row(s)")
                    elif ext == "json":
                        records = StructuredParser.parse_ats_json(filepath)
                        for record in records:
                            pipeline.ingest_record(record)
                        parse_log.append(f"JSON: {filename} → {len(records)} record(s)")
                    elif ext in ("pdf", "docx"):
                        record = ResumeParser.parse(filepath)
                        pipeline.ingest_record(record)
                        parse_log.append(f"Resume: {filename}")
                    elif ext == "txt":
                        record = UnstructuredParser.parse_notes(filepath)
                        pipeline.ingest_record(record)
                        parse_log.append(f"Notes: {filename}")
                except Exception as exc:
                    errors.append(f"{filename}: {exc}")

            profiles = pipeline.get_all_profiles()

            try:
                final_output = ProjectionLayer.project(profiles, config_path)
            except Exception as exc:
                st.error(f"Projection error: {exc}")
                st.stop()

            st.success(
                f"Resolved **{len(profiles)}** unique candidate(s) from "
                f"{len(all_uploads)} uploaded file(s)."
            )

            if parse_log:
                with st.expander("Parsing log"):
                    for entry in parse_log:
                        st.text(entry)

            if errors:
                with st.expander("Parsing errors (non-fatal)"):
                    for err in errors:
                        st.warning(err)

            tab_projected, tab_canonical = st.tabs(["Projected Output", "Canonical Profiles"])

            with tab_projected:
                st.json(final_output)
                st.download_button(
                    label="Download projected JSON",
                    data=json.dumps(final_output, indent=2),
                    file_name="projected_profiles.json",
                    mime="application/json",
                )

            with tab_canonical:
                canonical = [p.to_dict() for p in profiles]
                st.json(canonical)
                st.download_button(
                    label="Download canonical JSON",
                    data=json.dumps(canonical, indent=2),
                    file_name="canonical_profiles.json",
                    mime="application/json",
                )
