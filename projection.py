from typing import Dict, Any, List, Optional
from models import CanonicalProfile
from normalize import Normalizer
import json
import re


class ProjectionError(ValueError):
    pass


class ProjectionLayer:
    @staticmethod
    def project(profiles: List[CanonicalProfile], config_path: str) -> List[Dict[str, Any]]:
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
        return [ProjectionLayer._project_one(p, config) for p in profiles]

    @staticmethod
    def project_from_config(profiles: List[CanonicalProfile], config: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [ProjectionLayer._project_one(p, config) for p in profiles]

    @staticmethod
    def _project_one(profile: CanonicalProfile, config: Dict[str, Any]) -> Dict[str, Any]:
        profile_dict = profile.to_dict()
        output: Dict[str, Any] = {}
        on_missing = config.get("on_missing", "null")

        for field_req in config.get("fields", []):
            target_path = field_req["path"]
            source_key = field_req.get("from", target_path)
            value = ProjectionLayer._resolve_path(profile_dict, source_key)

            if field_req.get("normalize") == "E.164" and isinstance(value, str):
                value = Normalizer.phone_e164(value) or value
            elif field_req.get("normalize") == "canonical":
                if isinstance(value, list):
                    value = Normalizer.canonical_skills(value)
                elif isinstance(value, str):
                    value = Normalizer.canonical_skill(value)

            is_missing = value is None or value == "" or value == []

            if is_missing:
                if field_req.get("required") and on_missing == "error":
                    raise ProjectionError(
                        f"Required field missing for candidate {profile.candidate_id}: {target_path}"
                    )
                if on_missing == "omit":
                    continue
                output[target_path] = None
            else:
                output[target_path] = value

        if config.get("include_confidence", False):
            output["overall_confidence"] = profile_dict.get("overall_confidence", 0.0)

        if config.get("include_provenance", False):
            output["provenance"] = profile_dict.get("provenance", [])

        return output

    @staticmethod
    def _resolve_path(data: Dict[str, Any], path: str) -> Any:
        if path == "emails[0]":
            emails = data.get("emails") or []
            return emails[0] if emails else None
        if path == "phones[0]":
            phones = data.get("phones") or []
            return phones[0] if phones else None
        if path == "skills[].name":
            return [s["name"] for s in data.get("skills", [])]
        if path == "location.country":
            loc = data.get("location") or {}
            return loc.get("country")
        if path == "location.city":
            loc = data.get("location") or {}
            return loc.get("city")

        if "." in path and "[" not in path:
            parts = path.split(".")
            current: Any = data
            for part in parts:
                if not isinstance(current, dict):
                    return None
                current = current.get(part)
            return current

        return data.get(path)
