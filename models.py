import uuid
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

@dataclass
class CanonicalProfile:
    candidate_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    full_name: Optional[str] = None
    emails: List[str] = field(default_factory=list)
    phones: List[str] = field(default_factory=list)
    location: Optional[Dict[str, str]] = None
    links: Dict[str, Any] = field(default_factory=lambda: {"other": []})
    headline: Optional[str] = None
    years_experience: Optional[int] = None
    skills: List[Dict[str, Any]] = field(default_factory=list)
    experience: List[Dict[str, Any]] = field(default_factory=list)
    education: List[Dict[str, Any]] = field(default_factory=list)
    provenance: List[Dict[str, Any]] = field(default_factory=list)
    overall_confidence: float = 0.0