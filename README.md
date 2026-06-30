# Multi-Source Candidate Profile Transformer

A Python application that combines candidate information from multiple sources into a single canonical profile. It ingests structured recruiter content and unstructured resume content, normalizes values, merges duplicates, and projects the result into a configurable JSON schema.

## Overview

This project is designed to help transform messy candidate data into a clean, explainable, and trustworthy profile. The pipeline supports:

- Structured inputs such as recruiter CSV exports
- Unstructured inputs such as Resume (PDFs and DOCX) 
- Normalization for phone numbers, locations, and skills etc.
- Confidence-based merging to avoid low-quality data polluting the result
- Traceable provenance for each populated field
- Configurable output projection through a JSON config file

## Key Features

- Merge candidate records from multiple files into one profile per person
- Deduplicate emails, phone numbers, skills, experience, and education entries
- Normalize common fields like phone numbers and country codes etc.
- Preserve provenance and confidence metadata
- Provide a Streamlit-based interface for uploading data and viewing generated output

## Project Structure

```text
app.py
config.py
constants.py
models.py
normalize.py
parsers.py
pipeline.py
projection.py
Requirements.txt
```

## Requirements

- Python 3.9+
- pip

Install dependencies:

```bash
pip install -r Requirements.txt
```

Download the SpaCy language model:

```bash
python -m spacy download en_core_web_sm
```

## Running the Application

Start the Streamlit app:

```bash
streamlit run app.py
```

The app allows you to upload:

- Recruiter CSV files
- Resume PDF or DOCX files

It then runs the transformation pipeline and displays both canonical profiles and projected JSON output.

## How It Works

1. Parsing
   - Structured sources are parsed from CSV.
   - Resume files are extracted into text and interpreted for candidate details.

2. Normalization
   - Phone numbers, locations, links, and skill labels are normalized.

3. Merging
   - Records are deduplicated and merged into a single canonical profile per candidate.

4. Projection
   - The final output is reshaped using the configuration in config file or a custom projection file.

## Configuration

The default projection configuration lives in config.py and defines which fields should be included in the final output, how values should be mapped, and whether confidence/provenance should be included.

You can customize the output structure by editing the JSON configuration used by the projection layer.

## Notes

- The pipeline prefers high-confidence, verified values over low-confidence guesses.
- Missing or malformed values are handled gracefully rather than causing a crash.
- Provenance is preserved so each field can be traced back to its source and processing method.
