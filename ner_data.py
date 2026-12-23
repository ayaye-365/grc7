import re
from typing import Iterable


ENTITY_TYPES = (
    "PERSONNE",
    "CIN",
    "PASSEPORT",
    "TELEPHONE",
    "RIB",
    "IBAN",
    "ADRESSE",
    "DATE_NAISSANCE",
    "ICE",
    "EMAIL",
    "CARTE_BANCAIRE",
    "ADRESSE_IP",
    "API_KEY",
    "CLE_PRIVEE",
    "PLAQUE_MAROC",
    "SALAIRE",
)

ENTITY_TYPE_ALIASES = {
    "CIN_MAROC": "CIN",
    "TELEPHONE_MAROC": "TELEPHONE",
    "RIB_MAROC": "RIB",
    "ADRESSE_POSTALE": "ADRESSE",
    "PER": "PERSONNE",
    "PERSON": "PERSONNE",
}

APP_ENTITY_TYPES = {
    "CIN": "CIN_MAROC",
    "TELEPHONE": "TELEPHONE_MAROC",
    "RIB": "RIB_MAROC",
    "ADRESSE": "ADRESSE_POSTALE",
}

BIO_LABELS = ("O",) + tuple(
    prefix + entity_type
    for entity_type in ENTITY_TYPES
    for prefix in ("B-", "I-")
)


def canonical_entity_type(entity_type: str) -> str:
    canonical = ENTITY_TYPE_ALIASES.get(entity_type.upper(), entity_type.upper())
    if canonical not in ENTITY_TYPES:
        raise ValueError(f"Catégorie NER inconnue: {entity_type}")
    return canonical


def labeled_document(
    text: str,
    entities: Iterable[dict],
    *,
    document_id: str,
    template_id: str,
    language: str,
    source: str = "synthetic",
    source_license: str | None = None,
    source_attribution: str | None = None,
) -> dict:
    annotations = []
    for entity in sorted(entities, key=lambda item: (item["start"], item["end"])):
        start, end = int(entity["start"]), int(entity["end"])
        entity_type = canonical_entity_type(
            entity.get("label", entity.get("entity_type", ""))
        )
        if start < 0 or end > len(text) or start >= end:
            raise ValueError("Plage d'annotation NER invalide")
        if annotations and start < annotations[-1]["end"]:
            raise ValueError("Les annotations NER ne doivent pas se chevaucher")
        annotations.append({
            "start": start,
            "end": end,
            "label": entity_type,
            "text": text[start:end],
        })

    tokens = []
    offsets = []
    for match in re.finditer(r"\S+", text):
        tokens.append(match.group())
        offsets.append(match.span())

    tags = ["O"] * len(tokens)
    for entity in annotations:
        overlapping = [
            index
            for index, (start, end) in enumerate(offsets)
            if start < entity["end"] and end > entity["start"]
        ]
        if not overlapping:
            raise ValueError("Annotation sans token correspondant")
        for position, index in enumerate(overlapping):
            tags[index] = ("B-" if position == 0 else "I-") + entity["label"]

    return {
        "document_id": document_id,
        "template_id": template_id,
        "language": language,
        "source": source,
        "source_license": source_license,
        "source_attribution": source_attribution,
        "text": text,
        "entities": annotations,
        "tokens": tokens,
        "ner_tags": tags,
    }
