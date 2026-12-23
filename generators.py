from datetime import date, timedelta

from faker import Faker
from faker.config import AVAILABLE_LOCALES


def faker_for_language(language: str, seed: int) -> Faker:
    preferred_locale = {"ar": "ar_MA", "en": "en_US"}.get(language, "fr_FR")
    locale = preferred_locale if preferred_locale in AVAILABLE_LOCALES else "fr_FR"
    fake = Faker(locale)
    fake.seed_instance(seed)
    return fake


class MoroccanSyntheticValues:
    def __init__(self, seed: int = 7):
        self._fakers = {
            language: faker_for_language(language, seed + offset)
            for offset, language in enumerate(("fr", "ar", "en"))
        }

    def for_document(self, sequence: int, language: str) -> dict[str, str]:
        fake = self._fakers[language]
        name = f"{fake.name()} Test{sequence:06d}"
        address = (
            f"TEST-{sequence:06d}, {fake.street_address()}, "
            f"Quartier fictif, Ville fictive, Maroc"
        ).replace("\n", ", ")
        birth_date = date(1970, 1, 1) + timedelta(days=(sequence * 137) % 16000)
        account = f"{sequence:016d}"
        rib = f"000000{account}00"
        if len(rib) != 24:
            raise ValueError("La structure du RIB synthétique est invalide")

        return {
            "PERSONNE": name,
            "CIN": f"ZZ{sequence:06d}",
            "PASSEPORT": f"TEST{sequence:05d}",
            "TELEPHONE": "+212 600 000 000",
            "RIB": rib,
            "IBAN": f"MA00{rib}",
            "ADRESSE": address,
            "DATE_NAISSANCE": birth_date.strftime("%d/%m/%Y"),
            "ICE": f"000{sequence:012d}",
            "EMAIL": f"personne.test{sequence:06d}@example.invalid",
            "CARTE_BANCAIRE": "4242424242424242",
            "ADRESSE_IP": "192.0.2.1",
            "API_KEY": f"api_key=TEST_{sequence:012d}_NOT_A_SECRET",
            "CLE_PRIVEE": "-----BEGIN PRIVATE KEY-----",
            "PLAQUE_MAROC": f"{sequence % 100000:05d}-A-7",
            "SALAIRE": f"{10_000 + sequence:,}".replace(",", " ") + " MAD",
        }
