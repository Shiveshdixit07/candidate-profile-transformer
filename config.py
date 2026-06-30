DEFAULT_CONFIG = """{
  "fields": [
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string", "required": true },
    { "path": "phone", "from": "phones[0]", "type": "string", "normalize": "E.164" },
    { "path": "location_city", "from": "location.city", "type": "string" },
    { "path": "location_country", "from": "location.country", "type": "string" },
    { "path": "headline", "type": "string" },
    { "path": "years_experience", "type": "number" },
    { "path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical" },
    { "path": "experience", "from": "experience", "type": "array" },
    { "path": "education", "from": "education", "type": "array" }
  ],
  "include_confidence": true,
  "include_provenance": true,
  "on_missing": "null"
}"""
