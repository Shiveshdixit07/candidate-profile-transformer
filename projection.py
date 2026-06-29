from typing import Dict, Any, List
from dataclasses import asdict
from models import CanonicalProfile
import json

class ProjectionLayer:
    @staticmethod
    def project(profiles: List[CanonicalProfile], config_path: str) -> List[Dict[str, Any]]:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
            
        projected_data = []
        for profile in profiles:
            profile_dict = asdict(profile)
            output = {}
            
            for field_req in config.get("fields", []):
                target_path = field_req.get("path")
                source_key = field_req.get("from", target_path)
                
                # Resolving nested arrays mapped to single outputs
                value = None
                if source_key == "emails[0]":
                    value = profile_dict["emails"][0] if profile_dict.get("emails") else None
                elif source_key == "phones[0]":
                    value = profile_dict["phones"][0] if profile_dict.get("phones") else None
                elif source_key == "skills[].name":
                    value = [s["name"] for s in profile_dict.get("skills", [])]
                else:
                    value = profile_dict.get(source_key)

                # Missing Value Policy
                if not value:
                    behavior = config.get("on_missing", "null")
                    if field_req.get("required") and behavior == "error":
                        raise ValueError(f"Required field missing for candidate {profile.candidate_id}: {target_path}")
                    elif behavior == "omit":
                        continue
                    elif behavior == "null":
                        output[target_path] = None
                else:
                    output[target_path] = value

            if config.get("include_provenance", False):
                output["provenance"] = profile_dict.get("provenance")
                
            projected_data.append(output)
            
        return projected_data