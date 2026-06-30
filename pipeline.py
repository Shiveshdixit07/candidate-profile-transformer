from typing import List, Dict, Any, Optional
from models import CanonicalProfile
from normalize import Normalizer


class TransformerPipeline:
    def __init__(self, confidence_threshold: float = 0.7):
        self.confidence_threshold = confidence_threshold
        self.profiles: Dict[str, CanonicalProfile] = {}
        self._field_confidence: Dict[str, Dict[str, float]] = {}

    def ingest_record(self, incoming: Dict[str, Any]):
        match_key = self._resolve_identity(incoming)

        if match_key and match_key in self.profiles:
            self._merge(self.profiles[match_key], incoming, match_key)
        else:
            profile = CanonicalProfile()
            key = match_key or profile.candidate_id
            self.profiles[key] = profile
            self._field_confidence[key] = {}
            self._merge(profile, incoming, key)

    def _resolve_identity(self, incoming: Dict[str, Any]) -> Optional[str]:
        emails = incoming.get("emails") or []
        if emails:
            email = emails[0].lower().strip()
            for key, profile in self.profiles.items():
                if email in [e.lower() for e in profile.emails]:
                    return key
            return email

        phones = incoming.get("phones") or []
        if phones:
            for key, profile in self.profiles.items():
                if phones[0] in profile.phones:
                    return key
            return phones[0]

        name = (incoming.get("full_name") or "").strip().lower()
        if name:
            for key, profile in self.profiles.items():
                if profile.full_name and profile.full_name.strip().lower() == name:
                    return key
        return None

    def _merge(self, profile: CanonicalProfile, incoming: Dict[str, Any], key: str):
        scores = incoming.get("confidence_scores", {})
        field_conf = self._field_confidence.setdefault(key, {})

        self._merge_scalar(profile, incoming, scores, field_conf, "full_name", "full_name")
        self._merge_scalar(profile, incoming, scores, field_conf, "headline", "headline")
        self._merge_scalar(profile, incoming, scores, field_conf, "years_experience", "years_experience")

        profile.emails = sorted(set(
            e.lower().strip() for e in profile.emails + incoming.get("emails", []) if e
        ))
        profile.phones = sorted(set(
            p for p in profile.phones + incoming.get("phones", []) if p
        ))

        if incoming.get("location") and scores.get("location", 0) >= self.confidence_threshold:
            if not profile.location or scores.get("location", 0) >= field_conf.get("location", 0):
                profile.location = incoming["location"]
                field_conf["location"] = scores.get("location", 0)

        incoming_links = incoming.get("links") or {}
        for link_key in ("linkedin", "github", "portfolio"):
            if incoming_links.get(link_key):
                profile.links[link_key] = incoming_links[link_key]
        profile.links["other"] = sorted(set(
            profile.links.get("other", []) + incoming_links.get("other", [])
        ))

        merged_skills = {s["name"].lower(): s for s in profile.skills}
        for skill in incoming.get("skills", []):
            if skill.get("confidence", 0) < self.confidence_threshold:
                continue
            name = skill["name"]
            existing = merged_skills.get(name.lower())
            if existing:
                existing["sources"] = sorted(set(existing["sources"] + skill.get("sources", [])))
                existing["confidence"] = max(existing["confidence"], skill["confidence"])
            else:
                merged_skills[name.lower()] = skill
        profile.skills = list(merged_skills.values())

        profile.experience = self._merge_experience(
            profile.experience, incoming.get("experience", [])
        )
        profile.education = self._merge_education(
            profile.education, incoming.get("education", [])
        )
        profile.provenance.extend(incoming.get("provenance", []))

        recomputed_years = self._compute_years_experience(profile.experience)
        if recomputed_years is not None:
            profile.years_experience = recomputed_years

        profile.overall_confidence = self._compute_overall_confidence(profile, field_conf, scores)

    @staticmethod
    def _experiences_match(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        title_a = (a.get("title") or "").lower().strip()
        title_b = (b.get("title") or "").lower().strip()
        if not title_a or title_a != title_b:
            return False
        company_a = (a.get("company") or "").lower().strip()
        company_b = (b.get("company") or "").lower().strip()
        if company_a and company_b:
            return company_a in company_b or company_b in company_a
        return True

    @staticmethod
    def _merge_experience_entry(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
        summary_parts = [p for p in (a.get("summary"), b.get("summary")) if p]
        return {
            "company": a.get("company") or b.get("company") or "",
            "title": a.get("title") or b.get("title") or "",
            "start": a.get("start") or b.get("start"),
            "end": a.get("end") if a.get("end") is not None else b.get("end"),
            "summary": " ".join(summary_parts) if summary_parts else None,
        }

    def _merge_experience(
        self, existing: List[Dict[str, Any]], incoming: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        merged = list(existing)
        for entry in incoming:
            matched = False
            for idx, kept in enumerate(merged):
                if self._experiences_match(kept, entry):
                    merged[idx] = self._merge_experience_entry(kept, entry)
                    matched = True
                    break
            if not matched:
                merged.append(entry)
        return merged

    @staticmethod
    def _education_match(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        inst_a = (a.get("institution") or "").lower().strip()
        inst_b = (b.get("institution") or "").lower().strip()
        degree_a = (a.get("degree") or "").lower().strip()
        degree_b = (b.get("degree") or "").lower().strip()
        end_a = a.get("end_year")
        end_b = b.get("end_year")

        if inst_a and inst_b and (inst_a in inst_b or inst_b in inst_a):
            return True
        if end_a and end_b and end_a == end_b:
            if ("b.a" in degree_a or "bachelor" in degree_a) and (
                "b.a" in degree_b or "bachelor" in degree_b
            ):
                return True
            if ("associate" in degree_a and "associate" in degree_b):
                return True
        if degree_a and degree_b and degree_a[:10] == degree_b[:10]:
            return True
        return False

    def _merge_education(
        self, existing: List[Dict[str, Any]], incoming: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        merged = list(existing)
        for entry in incoming:
            matched = False
            for idx, kept in enumerate(merged):
                if self._education_match(kept, entry):
                    merged[idx] = {
                        "institution": kept.get("institution") or entry.get("institution") or "",
                        "degree": kept.get("degree") or entry.get("degree"),
                        "field": kept.get("field") or entry.get("field"),
                        "end_year": kept.get("end_year") or entry.get("end_year"),
                    }
                    matched = True
                    break
            if not matched:
                merged.append(entry)
        return merged

    @staticmethod
    def _compute_years_experience(experience: List[Dict[str, Any]]) -> Optional[float]:
        from datetime import datetime

        intervals: List[tuple[int, int]] = []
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
        merged: List[tuple[int, int]] = []
        for start, end in intervals:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        total_months = sum(end - start for start, end in merged)
        return round(total_months / 12, 1)

    def _merge_scalar(
        self,
        profile: CanonicalProfile,
        incoming: Dict[str, Any],
        scores: Dict[str, float],
        field_conf: Dict[str, float],
        attr: str,
        score_key: str,
    ):
        value = incoming.get(attr)
        if value is None:
            return
        conf = scores.get(score_key, 0)
        if conf < self.confidence_threshold:
            return
        current = getattr(profile, attr)
        if current is None or conf >= field_conf.get(score_key, 0):
            setattr(profile, attr, value)
            field_conf[score_key] = conf

    def _compute_overall_confidence(
        self,
        profile: CanonicalProfile,
        field_conf: Dict[str, float],
        latest_scores: Dict[str, float],
    ) -> float:
        all_scores = {**field_conf, **latest_scores}
        weights = {
            "full_name": 0.15,
            "emails": 0.20,
            "phones": 0.10,
            "experience": 0.20,
            "skills": 0.15,
            "education": 0.10,
            "headline": 0.05,
            "location": 0.05,
        }
        total_weight = 0.0
        weighted_sum = 0.0
        for field, weight in weights.items():
            if field == "emails" and profile.emails:
                weighted_sum += weight * all_scores.get("emails", 0.9)
                total_weight += weight
            elif field == "phones" and profile.phones:
                weighted_sum += weight * all_scores.get("phones", 0.9)
                total_weight += weight
            elif field == "experience" and profile.experience:
                weighted_sum += weight * all_scores.get("experience", 0.8)
                total_weight += weight
            elif field == "skills" and profile.skills:
                avg_skill = sum(s.get("confidence", 0) for s in profile.skills) / len(profile.skills)
                weighted_sum += weight * avg_skill
                total_weight += weight
            elif field == "education" and profile.education:
                weighted_sum += weight * all_scores.get("education", 0.75)
                total_weight += weight
            elif getattr(profile, field, None) is not None and field in all_scores:
                weighted_sum += weight * all_scores[field]
                total_weight += weight
        return round(weighted_sum / total_weight, 3) if total_weight else 0.0

    def get_all_profiles(self) -> List[CanonicalProfile]:
        self._field_confidence.clear()
        return list(self.profiles.values())
