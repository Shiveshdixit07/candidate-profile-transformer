import csv
import json
import re
import os
import pdfplumber
import docx
import spacy
from typing import List, Dict, Any, Optional, Tuple
from normalize import Normalizer

try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    raise RuntimeError("SpaCy model not found. Run: python -m spacy download en_core_web_sm")

SECTION_HEADERS = {
    "experience": re.compile(
        r"^(work\s+experience|professional\s+experience|employment\s+history|experience)\s*$",
        re.I,
    ),
    "education": re.compile(r"^(education|academic\s+background|qualifications)\s*$", re.I),
    "projects": re.compile(r"^projects\s*$", re.I),
    "skills": re.compile(
        r"^(skills|technical\s+skills|core\s+competencies|technologies)\s*$",
        re.I,
    ),
    "summary": re.compile(r"^(summary|professional\s+summary|profile|objective)\s*$", re.I),
}

DATE_RANGE_RE = re.compile(
    r"(\w+\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})\s*[-–—to]+\s*(\w+\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4}|present|current|now)",
    re.I,
)
EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+", re.I)
DEGREE_LINE_RE = re.compile(
    r"\b(Bachelor|Associate|Master|Ph\.?D|B\.?A\.?|B\.?S\.?|M\.?S\.?|M\.?A\.?|MBA)\b",
    re.I,
)
BULLET_PREFIX_RE = re.compile(r"^[•\-\*]\s*")

from normalize import SKILL_ALIASES


def _add_provenance(records: List[Dict], field: str, source: str, method: str):
    records.append({"field": field, "source": source, "method": method})


def _normalize_link(url: str) -> str:
    url = url.strip()
    if not url:
        return url
    if not url.startswith("http"):
        return f"https://{url}"
    return url


def _extract_links(text: str) -> Dict[str, Any]:
    links: Dict[str, Any] = {"other": []}
    linkedin = LINKEDIN_RE.search(text)
    if linkedin:
        links["linkedin"] = _normalize_link(linkedin.group(0))
    github = GITHUB_RE.search(text)
    if github:
        links["github"] = _normalize_link(github.group(0))
    return links


def _parse_company_line(line: str) -> str:
    line = line.strip()
    match = re.match(r"^(.*)\s+(.+,\s*[A-Z]{2})$", line)
    if match:
        return match.group(1).strip()
    return line


def _is_bullet_line(line: str) -> bool:
    return bool(BULLET_PREFIX_RE.match(line))


def _parse_title_date_line(line: str) -> Optional[Tuple[str, str, str]]:
    match = DATE_RANGE_RE.search(line)
    if not match:
        return None
    title = line[: match.start()].strip(" ,-|")
    if not title:
        return None
    return title, match.group(1), match.group(2)


def _end_date_yyyy_mm(end_raw: str) -> Optional[str]:
    if re.search(r"present|current|now", end_raw, re.I):
        return None
    return Normalizer.date_yyyy_mm(end_raw)


def _end_year_from_raw(end_raw: str) -> Optional[int]:
    normalized = _end_date_yyyy_mm(end_raw)
    if not normalized:
        return None
    return int(normalized.split("-")[0])


class StructuredParser:
    """Group A: Recruiter CSV Export and ATS JSON."""

    @staticmethod
    def parse_csv(file_path: str) -> List[Dict[str, Any]]:
        candidates = []
        filename = os.path.basename(file_path)

        with open(file_path, mode="r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return candidates

            normalized_headers = {h.lower().strip(): h for h in reader.fieldnames if h}

            for row_num, row in enumerate(reader, start=2):
                try:
                    record = StructuredParser._parse_csv_row(row, normalized_headers, filename, row_num)
                    if record:
                        candidates.append(record)
                except Exception:
                    continue
        return candidates

    @staticmethod
    def _parse_csv_row(
        row: Dict[str, str],
        headers: Dict[str, str],
        filename: str,
        row_num: int,
    ) -> Optional[Dict[str, Any]]:
        def get_col(*names: str) -> str:
            for name in names:
                key = headers.get(name.lower())
                if key and row.get(key):
                    return str(row[key]).strip()
            return ""

        name = get_col("name", "full_name", "candidate_name")
        email_raw = get_col("email", "email_address", "mail")
        phone_raw = get_col("phone", "phone_number", "mobile")
        company = get_col("current_company", "company", "employer")
        title = get_col("title", "job_title", "position")
        location_raw = get_col("location", "city")
        headline = get_col("headline", "summary")
        degree_raw = get_col("degree", "education")
        grad_year_raw = get_col("graduation_year", "grad_year", "year")
        linkedin_raw = get_col("linkedin", "linkedin_url")
        github_raw = get_col("github", "github_url")

        if not any([name, email_raw, phone_raw]):
            return None

        provenance: List[Dict[str, str]] = []
        confidence_scores: Dict[str, float] = {}

        emails = []
        if email_raw:
            email = email_raw.lower().strip()
            if EMAIL_RE.fullmatch(email) or "@" in email:
                emails = [email]
                _add_provenance(provenance, "emails", filename, "csv_column_map")
                confidence_scores["emails"] = 1.0

        phones = []
        if phone_raw:
            phone_norm = Normalizer.phone_e164(phone_raw)
            if phone_norm:
                phones = [phone_norm]
                _add_provenance(provenance, "phones", filename, "csv_column_map")
                confidence_scores["phones"] = 1.0

        experience = []
        if company or title:
            experience.append({
                "company": company,
                "title": title,
                "start": None,
                "end": None,
                "summary": None,
            })
            _add_provenance(provenance, "experience", filename, "csv_column_map")
            confidence_scores["experience"] = 0.95

        education = []
        if degree_raw or grad_year_raw:
            end_year = None
            if grad_year_raw:
                try:
                    end_year = int(str(grad_year_raw).strip())
                except ValueError:
                    end_year = None
            field_match = re.search(r"\bin\b\s+(.+)$", degree_raw, re.I) if degree_raw else None
            institution = get_col("school", "university", "institution", "college")
            education.append({
                "institution": institution,
                "degree": degree_raw or None,
                "field": field_match.group(1).strip() if field_match else None,
                "end_year": end_year,
            })
            _add_provenance(provenance, "education", filename, "csv_column_map")
            confidence_scores["education"] = 0.95

        links: Dict[str, Any] = {"other": []}
        if linkedin_raw:
            links["linkedin"] = _normalize_link(linkedin_raw)
            _add_provenance(provenance, "links.linkedin", filename, "csv_column_map")
            confidence_scores["links"] = 0.95
        if github_raw:
            links["github"] = _normalize_link(github_raw)
            _add_provenance(provenance, "links.github", filename, "csv_column_map")
            confidence_scores["links"] = 0.95

        location = Normalizer.parse_location(location_raw) if location_raw else None
        if location:
            _add_provenance(provenance, "location", filename, "csv_column_map")
            confidence_scores["location"] = 0.9

        record: Dict[str, Any] = {
            "full_name": name or None,
            "emails": emails,
            "phones": phones,
            "location": location,
            "links": links,
            "headline": headline or None,
            "experience": experience,
            "education": education,
            "provenance": provenance,
            "confidence_scores": confidence_scores,
            "_source_row": row_num,
        }

        if name:
            _add_provenance(provenance, "full_name", filename, "csv_column_map")
            confidence_scores["full_name"] = 1.0
        if headline:
            _add_provenance(provenance, "headline", filename, "csv_column_map")
            confidence_scores["headline"] = 0.95

        return record

    @staticmethod
    def parse_ats_json(file_path: str) -> List[Dict[str, Any]]:
        filename = os.path.basename(file_path)
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        records = data if isinstance(data, list) else [data]
        candidates = []
        for row in records:
            fname = row.get("first_name", "")
            lname = row.get("last_name", "")
            full_name = f"{fname} {lname}".strip()
            email = row.get("mail_addr") or row.get("email")
            phone_raw = row.get("phone") or row.get("phone_number")

            provenance: List[Dict[str, str]] = []
            confidence_scores: Dict[str, float] = {}

            emails = [email.lower().strip()] if email else []
            if emails:
                _add_provenance(provenance, "emails", filename, "json_key_map")
                confidence_scores["emails"] = 1.0

            phones = []
            if phone_raw:
                phone_norm = Normalizer.phone_e164(str(phone_raw))
                if phone_norm:
                    phones = [phone_norm]
                    _add_provenance(provenance, "phones", filename, "json_key_map")
                    confidence_scores["phones"] = 1.0

            if full_name:
                _add_provenance(provenance, "full_name", filename, "json_key_map")
                confidence_scores["full_name"] = 1.0

            candidates.append({
                "full_name": full_name or None,
                "emails": emails,
                "phones": phones,
                "provenance": provenance,
                "confidence_scores": confidence_scores,
            })
        return candidates


class ResumeParser:
    """Group B: Resume files PDF."""

    @staticmethod
    def extract_text(file_path: str) -> str:
        ext = file_path.lower().split(".")[-1]
        if ext == "pdf":
            with pdfplumber.open(file_path) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        if ext == "docx":
            document = docx.Document(file_path)
            return "\n".join(para.text for para in document.paragraphs)
        return ""

    @staticmethod
    def parse(file_path: str) -> Dict[str, Any]:
        text = ResumeParser.extract_text(file_path)
        filename = os.path.basename(file_path)
        if not text.strip():
            return {
                "provenance": [],
                "confidence_scores": {},
            }

        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        provenance: List[Dict[str, str]] = []
        confidence_scores: Dict[str, float] = {}

        emails = list(dict.fromkeys(m.lower() for m in EMAIL_RE.findall(text)))
        if emails:
            _add_provenance(provenance, "emails", filename, "regex")
            confidence_scores["emails"] = 0.95

        phones = Normalizer.extract_phones(text)
        if phones:
            _add_provenance(provenance, "phones", filename, "phonenumbers")
            confidence_scores["phones"] = 0.90

        links = _extract_links(text)
        if links.get("linkedin"):
            _add_provenance(provenance, "links.linkedin", filename, "regex")
            confidence_scores["links"] = 0.85
        if links.get("github"):
            _add_provenance(provenance, "links.github", filename, "regex")
            confidence_scores["links"] = 0.85

        full_name = ResumeParser._extract_name(text, lines)
        if full_name:
            _add_provenance(provenance, "full_name", filename, "spacy_ner")
            confidence_scores["full_name"] = 0.65

        sections = ResumeParser._split_sections(lines)
        headline = ResumeParser._extract_headline(sections)
        if headline:
            _add_provenance(provenance, "headline", filename, "section_parse")
            confidence_scores["headline"] = 0.70

        skills = ResumeParser._extract_skills(sections, text, filename)
        if skills:
            _add_provenance(provenance, "skills", filename, "section_parse")
            confidence_scores["skills"] = 0.80

        experience = ResumeParser._extract_experience(sections, filename)
        if experience:
            _add_provenance(provenance, "experience", filename, "section_parse")
            confidence_scores["experience"] = 0.75

        education = ResumeParser._extract_education(sections, filename)
        if education:
            _add_provenance(provenance, "education", filename, "section_parse")
            confidence_scores["education"] = 0.75

        years_experience = ResumeParser._compute_years_experience(experience)
        if years_experience is not None:
            _add_provenance(provenance, "years_experience", filename, "date_inference")
            confidence_scores["years_experience"] = 0.70

        return {
            "full_name": full_name,
            "emails": emails,
            "phones": phones,
            "links": links,
            "headline": headline,
            "skills": skills,
            "experience": experience,
            "education": education,
            "years_experience": years_experience,
            "provenance": provenance,
            "confidence_scores": confidence_scores,
        }

    @staticmethod
    def _extract_name(text: str, lines: List[str]) -> Optional[str]:
        doc = nlp(text[:2000])
        for ent in doc.ents:
            if ent.label_ == "PERSON" and len(ent.text.split()) >= 2:
                return ent.text.strip()
        if lines:
            first_line = lines[0]
            if len(first_line.split()) <= 5 and not EMAIL_RE.search(first_line):
                return first_line
        return None

    @staticmethod
    def _split_sections(lines: List[str]) -> Dict[str, List[str]]:
        sections: Dict[str, List[str]] = {
            "header": [], "summary": [], "experience": [], "education": [],
            "projects": [], "skills": [],
        }
        current = "header"
        for line in lines:
            matched = False
            for section, pattern in SECTION_HEADERS.items():
                if pattern.match(line):
                    current = section
                    matched = True
                    break
            if not matched:
                sections[current].append(line)
        return sections

    @staticmethod
    def _extract_headline(sections: Dict[str, List[str]]) -> Optional[str]:
        summary_lines = sections.get("summary", [])
        if summary_lines:
            return " ".join(summary_lines[:2]).strip() or None
        header = sections.get("header", [])
        if len(header) > 1:
            candidate = header[1]
            if len(candidate) < 120 and not EMAIL_RE.search(candidate):
                return candidate
        return None

    @staticmethod
    def _extract_skills(sections: Dict[str, List[str]], text: str, filename: str) -> List[Dict[str, Any]]:
        skills: Dict[str, Dict[str, Any]] = {}
        skill_lines = sections.get("skills", [])

        def add_skill(raw: str):
            token = raw.strip()
            paren_match = re.search(r"\(([^)]+)\)", token)
            paren_value = paren_match.group(1).strip() if paren_match else None
            token = re.sub(r"\s*\([^)]*\)", "", token).strip()
            if not token or len(token) > 40:
                return
            if token.lower().startswith(("languages", "frameworks", "developer tools", "libraries")):
                return
            tokens_to_add = [token]
            if paren_value:
                tokens_to_add.append(paren_value)
            for piece in tokens_to_add:
                for sub in re.split(r"/", piece):
                    sub = sub.strip()
                    if not sub:
                        continue
                    canonical = Normalizer.canonical_skill(sub)
                    key = canonical.lower()
                    if key not in skills:
                        skills[key] = {
                            "name": canonical,
                            "confidence": 0.80,
                            "sources": [filename],
                        }

        for line in skill_lines:
            if ":" in line:
                _, items = line.split(":", 1)
                for part in re.split(r"[,/]", items):
                    add_skill(part)
            else:
                for part in re.split(r"[,;|]", line):
                    add_skill(part)

        return list(skills.values())

    @staticmethod
    def _extract_experience(sections: Dict[str, List[str]], filename: str) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        exp_lines = sections.get("experience", [])
        if not exp_lines:
            return entries

        current: Optional[Dict[str, Any]] = None
        for line in exp_lines:
            if _is_bullet_line(line):
                if current:
                    bullet = BULLET_PREFIX_RE.sub("", line).strip()
                    summary = current.get("summary")
                    current["summary"] = f"{summary} {bullet}".strip() if summary else bullet
                continue

            title_date = _parse_title_date_line(line)
            if title_date:
                if current:
                    entries.append(current)
                title, start_raw, end_raw = title_date
                current = {
                    "company": "",
                    "title": title,
                    "start": Normalizer.date_yyyy_mm(start_raw),
                    "end": _end_date_yyyy_mm(end_raw),
                    "summary": None,
                }
                continue

            if current and not current.get("company"):
                current["company"] = _parse_company_line(line)
                continue

        if current and (current.get("company") or current.get("title")):
            entries.append(current)
        return [e for e in entries if e.get("company") or e.get("title")]

    @staticmethod
    def _extract_education(sections: Dict[str, List[str]], filename: str) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        pending_institution: Optional[str] = None

        for line in sections.get("education", []):
            if DEGREE_LINE_RE.search(line) or DATE_RANGE_RE.search(line):
                date_match = DATE_RANGE_RE.search(line)
                end_year = _end_year_from_raw(date_match.group(2)) if date_match else None
                degree_text = line[: date_match.start()].strip(" ,-|") if date_match else line
                field_match = re.search(r"\bin\b\s+([^,]+)", degree_text, re.I)
                entries.append({
                    "institution": pending_institution or "",
                    "degree": degree_text or None,
                    "field": field_match.group(1).strip() if field_match else None,
                    "end_year": end_year,
                })
                pending_institution = None
            else:
                pending_institution = _parse_company_line(line) or line.strip()
        return entries

    @staticmethod
    def _compute_years_experience(experience: List[Dict[str, Any]]) -> Optional[float]:
        if not experience:
            return None
        from datetime import datetime

        intervals: List[Tuple[int, int]] = []
        now = datetime.now()
        for exp in experience:
            start = exp.get("start")
            if not start:
                continue
            try:
                sy, sm = map(int, start.split("-"))
                if exp.get("end"):
                    ey, em = map(int, exp["end"].split("-"))
                else:
                    ey, em = now.year, now.month
                start_month = sy * 12 + sm
                end_month = ey * 12 + em
                if end_month >= start_month:
                    intervals.append((start_month, end_month))
            except (ValueError, AttributeError):
                continue
        if not intervals:
            return None

        intervals.sort()
        merged: List[Tuple[int, int]] = []
        for start, end in intervals:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))

        total_months = sum(end - start for start, end in merged)
        return round(total_months / 12, 1)


class UnstructuredParser:
    """Group B: Recruiter notes (.txt)."""

    @staticmethod
    def parse_notes(file_path: str) -> Dict[str, Any]:
        filename = os.path.basename(file_path)
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()

        provenance: List[Dict[str, str]] = []
        confidence_scores: Dict[str, float] = {}

        emails = list(dict.fromkeys(m.lower() for m in EMAIL_RE.findall(text)))
        if emails:
            _add_provenance(provenance, "emails", filename, "regex")
            confidence_scores["emails"] = 0.85

        phones = Normalizer.extract_phones(text)
        if phones:
            _add_provenance(provenance, "phones", filename, "phonenumbers")
            confidence_scores["phones"] = 0.80

        full_name = None
        doc = nlp(text[:1500])
        for ent in doc.ents:
            if ent.label_ == "PERSON":
                full_name = ent.text
                break
        if full_name:
            _add_provenance(provenance, "full_name", filename, "spacy_ner")
            confidence_scores["full_name"] = 0.55

        return {
            "full_name": full_name,
            "emails": emails,
            "phones": phones,
            "provenance": provenance,
            "confidence_scores": confidence_scores,
        }

    @staticmethod
    def parse(file_path: str) -> Dict[str, Any]:
        ext = file_path.lower().split(".")[-1]
        if ext in ("pdf", "docx"):
            return ResumeParser.parse(file_path)
        if ext == "txt":
            return UnstructuredParser.parse_notes(file_path)
        return {"provenance": [], "confidence_scores": {}}
