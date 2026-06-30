import re
import phonenumbers
import pycountry
from typing import Optional, List
from constants import US_STATE_CODES,SKILL_ALIASES,months

class Normalizer:
    @staticmethod
    def phone_e164(phone: str, default_region: str = "US") -> Optional[str]:
        if not phone or not str(phone).strip():
            return None
        try:
            parsed = phonenumbers.parse(str(phone).strip(), default_region)
            if phonenumbers.is_valid_number(parsed) or phonenumbers.is_possible_number(parsed):
                return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        except phonenumbers.NumberParseException:
            pass
        return None

    @staticmethod
    def extract_phones(text: str, default_region: str = "US") -> List[str]:
        from phonenumbers import PhoneNumberMatcher

        found: List[str] = []
        for match in PhoneNumberMatcher(text, default_region):
            try:
                if phonenumbers.is_valid_number(match.number) or phonenumbers.is_possible_number(match.number):
                    formatted = phonenumbers.format_number(
                        match.number, phonenumbers.PhoneNumberFormat.E164
                    )
                    if formatted not in found:
                        found.append(formatted)
            except Exception:
                continue

        if not found:
            header = "\n".join(text.splitlines()[:2])
            for token in re.split(r"[|,\s]+", header):
                token = token.strip()
                if sum(c.isdigit() for c in token) >= 7:
                    formatted = Normalizer.phone_e164(token, default_region)
                    if formatted and formatted not in found:
                        found.append(formatted)
        return found

    @staticmethod
    def location_iso(country_string: str) -> Optional[str]:
        if not country_string:
            return None
        country_string = country_string.strip()
        if len(country_string) == 2 and country_string.isalpha():
            return country_string.upper()
        try:
            country = pycountry.countries.get(name=country_string)
            if not country:
                country = pycountry.countries.search_fuzzy(country_string)[0]
            return country.alpha_2
        except (LookupError, IndexError, AttributeError):
            return None

    @staticmethod
    def parse_location(raw: str) -> Optional[dict]:
        if not raw or not raw.strip():
            return None
        parts = [p.strip() for p in re.split(r"[,|/]", raw) if p.strip()]
        if not parts:
            return None
        location = {"city": "", "region": "", "country": ""}
        if len(parts) == 1:
            iso = Normalizer.location_iso(parts[0])
            if iso:
                location["country"] = iso
            else:
                location["city"] = parts[0]
        elif len(parts) == 2:
            location["city"] = parts[0]
            region_code = parts[1].upper()
            if region_code in US_STATE_CODES:
                location["region"] = region_code
                location["country"] = "US"
            else:
                iso = Normalizer.location_iso(parts[1])
                location["country"] = iso or parts[1]
        else:
            location["city"] = parts[0]
            location["region"] = parts[1]
            region_code = parts[-1].upper()
            if region_code in US_STATE_CODES:
                location["country"] = "US"
            else:
                iso = Normalizer.location_iso(parts[-1])
                location["country"] = iso or parts[-1]
        if not any(location.values()):
            return None
        return location

    @staticmethod
    def date_yyyy_mm(date_str: str) -> Optional[str]:
        if not date_str:
            return None
        date_clean = str(date_str).lower().strip()
        if date_clean in ("present", "current", "now", "ongoing"):
            return None

        year_match = re.search(r"\b(19|20)\d{2}\b", date_clean)
        if not year_match:
            return None
        year = year_match.group(0)

       
        for i, month in enumerate(months):
            if month in date_clean:
                return f"{year}-{i + 1:02d}"

        month_num = re.search(r"\b(0?[1-9]|1[0-2])\b", date_clean)
        if month_num:
            return f"{year}-{int(month_num.group(0)):02d}"
        return f"{year}-01"

    @staticmethod
    def canonical_skill(name: str) -> str:
        if not name:
            return name
        key = name.strip().lower()
        return SKILL_ALIASES.get(key, name.strip().title())

    @staticmethod
    def canonical_skills(names: List[str]) -> List[str]:
        seen = set()
        result = []
        for name in names:
            canonical = Normalizer.canonical_skill(name)
            if canonical.lower() not in seen:
                seen.add(canonical.lower())
                result.append(canonical)
        return result
