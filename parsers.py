import csv
import json
import re
import os
import pdfplumber
import docx
import spacy
from typing import List, Dict, Any
from normalize import Normalizer

# Load NLP Model once
try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    raise RuntimeError("SpaCy model not found. Run: python -m spacy download en_core_web_sm")

class StructuredParser:
    """Handles Group A: CSV and JSON files."""
    @staticmethod
    def parse_csv(file_path: str) -> List[Dict[str, Any]]:
        candidates = []
        filename = os.path.basename(file_path)
        with open(file_path, mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                emails = [row['email'].strip()] if row.get('email') else []
                phone_norm = Normalizer.phone_e164(row.get('phone', ''))
                
                candidates.append({
                    "full_name": row.get('name', '').strip(),
                    "emails": emails,
                    "phones": [phone_norm] if phone_norm else [],
                    "experience": [{"company": row.get('current_company', '').strip(), "title": row.get('title', '').strip(), "start": None, "end": None, "summary": None}] if row.get('current_company') else [],
                    "provenance": [{"field": "full_name", "source": filename, "method": "csv_column_map"}],
                    "confidence_scores": {"full_name": 1.0, "emails": 1.0, "phones": 1.0, "experience": 0.9}
                })
        return candidates

    @staticmethod
    def parse_ats_json(file_path: str) -> List[Dict[str, Any]]:
        filename = os.path.basename(file_path)
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Handle both single object and list of objects
        records = data if isinstance(data, list) else [data]
        candidates = []
        for row in records:
            # Handle mis-matched schema names per requirements
            fname = row.get('first_name', '')
            lname = row.get('last_name', '')
            full_name = f"{fname} {lname}".strip()
            
            email = row.get('mail_addr') or row.get('email')
            
            candidates.append({
                "full_name": full_name,
                "emails": [email] if email else [],
                "provenance": [{"field": "full_name", "source": filename, "method": "json_key_map"}],
                "confidence_scores": {"full_name": 1.0, "emails": 1.0}
            })
        return candidates

class UnstructuredParser:
    """Handles Group B: PDF, DOCX, and TXT files via NLP and Regex."""
    @staticmethod
    def extract_text(file_path: str) -> str:
        ext = file_path.lower().split('.')[-1]
        text = ""
        if ext == 'pdf':
            with pdfplumber.open(file_path) as pdf:
                text = "\n".join([page.extract_text() or "" for page in pdf.pages])
        elif ext == 'docx':
            doc = docx.Document(file_path)
            text = "\n".join([para.text for para in doc.paragraphs])
        elif ext == 'txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
        return text

    @staticmethod
    def parse(file_path: str) -> Dict[str, Any]:
        text = UnstructuredParser.extract_text(file_path)
        filename = os.path.basename(file_path)
        
        # Deterministic Regex Extractions
        email_matches = list(set(re.findall(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', text)))
        phone_matches = re.findall(r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b', text)
        phones = list(set([Normalizer.phone_e164(p) for p in phone_matches if Normalizer.phone_e164(p)]))

        # NLP Extractions (NER)
        doc = nlp(text)
        skills = []
        # Fallback technology skill check using known entities or rule-based matching
        tech_keywords = {"python", "java", "react", "aws", "sql", "docker", "kubernetes", "c++", "javascript"}
        for token in doc:
            if token.text.lower() in tech_keywords:
                skills.append({"name": token.text.title(), "confidence": 0.85, "sources": [filename]})
        
        # Deduplicate skills
        unique_skills = list({s["name"]: s for s in skills}.values())

        # Naive Name Extraction (First PERSON entity or first line)
        extracted_name = None
        for ent in doc.ents:
            if ent.label_ == "PERSON":
                extracted_name = ent.text
                break
        if not extracted_name and text.strip():
            extracted_name = text.split('\n')[0].strip()

        return {
            "full_name": extracted_name,
            "emails": email_matches,
            "phones": phones,
            "skills": unique_skills,
            "provenance": [
                {"field": "emails", "source": filename, "method": "regex"},
                {"field": "skills", "source": filename, "method": "spacy_ner"}
            ],
            "confidence_scores": {
                "full_name": 0.6, # Low confidence for unstructured names
                "emails": 0.95,
                "phones": 0.90,
                "skills": 0.85
            }
        }