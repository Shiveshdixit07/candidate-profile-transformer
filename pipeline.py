from typing import List, Dict, Any
from models import CanonicalProfile

class TransformerPipeline:
    def __init__(self, confidence_threshold: float = 0.7):
        self.confidence_threshold = confidence_threshold
        self.profiles: Dict[str, CanonicalProfile] = {} # Keyed by primary email

    def ingest_record(self, incoming: Dict[str, Any]):
        # Identity Resolution: Match by first available email
        primary_email = incoming.get("emails")[0] if incoming.get("emails") else None
        
        if primary_email and primary_email in self.profiles:
            # Merge with existing profile
            existing = self.profiles[primary_email]
            self._merge(existing, incoming)
        else:
            # Create new canonical profile
            new_profile = CanonicalProfile()
            self._merge(new_profile, incoming)
            # Use email as key, or fallback to generated ID
            key = primary_email if primary_email else new_profile.candidate_id
            self.profiles[key] = new_profile

    def _merge(self, profile: CanonicalProfile, incoming: Dict[str, Any]):
        scores = incoming.get("confidence_scores", {})
        
        # "Wrong-but-confident is worse than honestly-empty" filter
        if scores.get("full_name", 0) >= self.confidence_threshold:
            # Only overwrite if new confidence is strictly higher
            if not profile.full_name or scores.get("full_name", 0) > getattr(profile, "_name_conf", 0):
                profile.full_name = incoming.get("full_name")
                profile._name_conf = scores.get("full_name", 0) # Internal tracker

        profile.emails = list(set(profile.emails + incoming.get("emails", [])))
        profile.phones = list(set(profile.phones + incoming.get("phones", [])))
        
        # Merge Skills securely
        merged_skills = {s["name"]: s for s in profile.skills}
        for s in incoming.get("skills", []):
            if s["confidence"] >= self.confidence_threshold:
                if s["name"] in merged_skills:
                    merged_skills[s["name"]]["sources"] = list(set(merged_skills[s["name"]]["sources"] + s["sources"]))
                else:
                    merged_skills[s["name"]] = s
        profile.skills = list(merged_skills.values())

        profile.experience.extend(incoming.get("experience", []))
        profile.provenance.extend(incoming.get("provenance", []))

    def get_all_profiles(self) -> List[CanonicalProfile]:
        # Remove internal trackers before returning
        for p in self.profiles.values():
            if hasattr(p, "_name_conf"):
                delattr(p, "_name_conf")
        return list(self.profiles.values())