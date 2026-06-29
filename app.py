import streamlit as st
import os
import json
import tempfile
from parsers import StructuredParser, UnstructuredParser
from pipeline import TransformerPipeline
from projection import ProjectionLayer

# --- Page Configuration ---
st.set_page_config(page_title="Candidate Profile Transformer", layout="wide")
st.title("🧩 Multi-Source Candidate Profile Transformer")
st.markdown("Upload candidate files (CSV, JSON, PDF, DOCX, TXT) to merge and normalize them into a canonical JSON profile.")

# --- Default Projection Config ---
DEFAULT_CONFIG = """{
  "fields": [
    { "path": "full_name", "required": true },
    { "path": "primary_email", "from": "emails[0]", "required": true },
    { "path": "phone", "from": "phones[0]" },
    { "path": "skills", "from": "skills[].name" },
    { "path": "experience", "from": "experience" }
  ],
  "include_confidence": true,
  "include_provenance": true,
  "on_missing": "null"
}"""

# --- UI Layout ---
col1, col2 = st.columns([1, 1])

with col1:
    st.subheader("1. Input Sources")
    uploaded_files = st.file_uploader(
        "Upload Candidate Files", 
        accept_multiple_files=True,
        type=["csv", "json", "pdf", "docx", "txt"]
    )
    
    confidence_threshold = st.slider(
        "Confidence Threshold Filter", 
        min_value=0.0, max_value=1.0, value=0.7, step=0.05,
        help="Data extracted with a confidence score below this threshold will be discarded."
    )

with col2:
    st.subheader("2. Projection Configuration")
    config_text = st.text_area("Edit config.json", value=DEFAULT_CONFIG, height=250)

# --- Processing Pipeline ---
if st.button("Run Transformation Pipeline", type="primary"):
    if not uploaded_files:
        st.warning("Please upload at least one candidate file to begin.")
        st.stop()
        
    try:
        # Validate JSON config first
        config_data = json.loads(config_text)
    except json.JSONDecodeError:
        st.error("Invalid JSON configuration. Please check your syntax.")
        st.stop()

    with st.spinner("Processing documents and resolving entities..."):
        # Use a temporary directory to handle Streamlit's in-memory uploaded files
        with tempfile.TemporaryDirectory() as temp_dir:
            
            # Save uploaded files to temp dir
            for uploaded_file in uploaded_files:
                file_path = os.path.join(temp_dir, uploaded_file.name)
                with open(file_path, "wb") as f:
                    f.write(uploaded_file.getbuffer())
                    
            # Save config to temp dir
            config_path = os.path.join(temp_dir, "config.json")
            with open(config_path, "w") as f:
                f.write(config_text)

            # Initialize Pipeline
            pipeline = TransformerPipeline(confidence_threshold=confidence_threshold)
            
            # Track parsing status
            success_count = 0
            errors = []

            # Ingest Directory
            for filename in os.listdir(temp_dir):
                if filename == "config.json":
                    continue
                    
                filepath = os.path.join(temp_dir, filename)
                ext = filename.lower().split('.')[-1]
                
                try:
                    if ext == 'csv':
                        records = StructuredParser.parse_csv(filepath)
                        for r in records: pipeline.ingest_record(r)
                    elif ext == 'json':
                        records = StructuredParser.parse_ats_json(filepath)
                        for r in records: pipeline.ingest_record(r)
                    elif ext in ['pdf', 'docx', 'txt']:
                        record = UnstructuredParser.parse(filepath)
                        pipeline.ingest_record(record)
                    success_count += 1
                except Exception as e:
                    errors.append(f"{filename}: {str(e)}")

            # Extract Canonical Profiles & Project
            canonical_profiles = pipeline.get_all_profiles()
            try:
                final_output = ProjectionLayer.project(canonical_profiles, config_path)
                
                # --- Render Results ---
                st.success(f"Successfully processed {success_count} files. Resolved {len(canonical_profiles)} unique candidate(s).")
                
                if errors:
                    with st.expander("Show Parsing Errors"):
                        for err in errors:
                            st.error(err)

                st.subheader("Final Projected Output")
                st.json(final_output)
                
                # Add a download button for the final JSON
                st.download_button(
                    label="Download Output JSON",
                    data=json.dumps(final_output, indent=2),
                    file_name="canonical_profiles.json",
                    mime="application/json"
                )

            except Exception as e:
                st.error(f"Projection Error: {str(e)}")