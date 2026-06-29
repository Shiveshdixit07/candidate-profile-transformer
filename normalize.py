import re
import phonenumbers
import pycountry
from typing import Optional

class Normalizer:
    @staticmethod
    def phone_e164(phone: str) -> Optional[str]:
        try:
            # Assume US as default region for parsing if no country code is provided
            parsed = phonenumbers.parse(phone, "US") 
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        except phonenumbers.NumberParseException:
            pass
        return None

    @staticmethod
    def location_iso(country_string: str) -> Optional[str]:
        if not country_string:
            return None
        try:
            # Try exact match first, then fuzzy
            country = pycountry.countries.get(name=country_string)
            if not country:
                country = pycountry.countries.search_fuzzy(country_string)[0]
            return country.alpha_2
        except (LookupError, IndexError):
            return None

    @staticmethod
    def date_yyyy_mm(date_str: str) -> Optional[str]:
        if not date_str:
            return None
        date_clean = str(date_str).lower().strip()
        year_match = re.search(r'\b(19|20)\d{2}\b', date_clean)
        if not year_match:
            return None
        year = year_match.group(0)
        
        months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
        for i, month in enumerate(months):
            if month in date_clean:
                return f"{year}-{i+1:02d}"
        return f"{year}-01"