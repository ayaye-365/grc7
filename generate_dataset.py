import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from generators import MoroccanSyntheticValues
from ner_data import labeled_document


KINDS = ("contrat", "facture", "email", "cv", "attestation")
LANGUAGES = ("fr", "ar", "en")

LITERALS = {
    "fr": {
        "contrat": (
            ("Contrat de travail — le dossier concerne ", "PERSONNE", ". CIN : ", "CIN",
             ". Date de naissance : ", "DATE_NAISSANCE", "\nAdresse : ", "ADRESSE",
             "\nPlaque d'immatriculation : ", "PLAQUE_MAROC", "\nSalaire : ", "SALAIRE", "."),
            ("Pour le présent contrat, ", "PERSONNE", " (CIN ", "CIN", "). Date de naissance : ",
             "DATE_NAISSANCE", "\nAdresse : ", "ADRESSE", "\nImmatriculation : ",
             "PLAQUE_MAROC", "\nSalaire : ", "SALAIRE", "."),
        ),
        "facture": (
            ("Facture de démonstration émise par ", "PERSONNE", " (ICE ", "ICE",
             "). RIB : ", "RIB", "; IBAN : ", "IBAN", ". Contact : ", "EMAIL",
             ". Carte de test : ", "CARTE_BANCAIRE", ". Salaire : ", "SALAIRE", "."),
            ("Le client ", "PERSONNE", " (ICE ", "ICE", ") règle par RIB ", "RIB",
             " / IBAN ", "IBAN", ". Reçu à l'adresse ", "EMAIL", ". Carte fictive : ",
             "CARTE_BANCAIRE", "; Salaire : ", "SALAIRE", "."),
        ),
        "email": (
            ("Bonjour, je suis ", "PERSONNE", ". Écrivez à ", "EMAIL", " ou appelez le ",
             "TELEPHONE", ". Adresse IP de test : ", "ADRESSE_IP", ". Clé API fictive : ",
             "API_KEY", "."),
            ("Message de ", "PERSONNE", " (", "EMAIL", ") : rappel au ", "TELEPHONE",
             ". Référence IP réservée aux exemples : ", "ADRESSE_IP", ". ", "API_KEY", "."),
        ),
        "cv": (
            ("CV de ", "PERSONNE", ". Téléphone : ", "TELEPHONE", "; e-mail : ", "EMAIL",
             "\nAdresse : ", "ADRESSE", "\nDate de naissance : ", "DATE_NAISSANCE",
             "\nSalaire souhaité : ", "SALAIRE", "."),
            ("Profil professionnel — ", "PERSONNE", ", date de naissance : ", "DATE_NAISSANCE",
             ". Joignable au ", "TELEPHONE", " / ", "EMAIL", "\nAdresse : ", "ADRESSE",
             "\nSalaire souhaité : ", "SALAIRE", "."),
        ),
        "attestation": (
            ("Attestation fictive pour ", "PERSONNE", ", CIN ", "CIN", ", passeport ",
             "PASSEPORT", ", ICE employeur ", "ICE", ". Marqueur de clé : ", "CLE_PRIVEE", "."),
            ("Nous certifions que ", "PERSONNE", " (CIN ", "CIN", ", passeport ",
             "PASSEPORT", ") travaille pour ICE ", "ICE", ". Clé factice : ", "CLE_PRIVEE", "."),
        ),
    },
    "ar": {
        "contrat": (
            ("عقد عمل تجريبي باسم ", "PERSONNE", "، رقم البطاقة الوطنية ", "CIN",
             "، تاريخ الميلاد ", "DATE_NAISSANCE", "، العنوان ", "ADRESSE",
             "، لوحة السيارة ", "PLAQUE_MAROC", "، الراتب ", "SALAIRE", "."),
            ("يخص هذا العقد ", "PERSONNE", " (بطاقة ", "CIN", ") المولود(ة) في ",
             "DATE_NAISSANCE", " والساكن(ة) في ", "ADRESSE", "، رقم التسجيل ",
             "PLAQUE_MAROC", "، الأجر ", "SALAIRE", "."),
        ),
        "facture": (
            ("فاتورة تجريبية باسم ", "PERSONNE", "، رقم ICE ", "ICE", "، RIB ", "RIB",
             "، IBAN ", "IBAN", "، البريد ", "EMAIL", "، البطاقة التجريبية ",
             "CARTE_BANCAIRE", "، المبلغ ", "SALAIRE", "."),
            ("الزبون ", "PERSONNE", " (ICE ", "ICE", ") يؤدي عبر RIB ", "RIB",
             " وIBAN ", "IBAN", ". للتواصل: ", "EMAIL", "؛ بطاقة وهمية ",
             "CARTE_BANCAIRE", "؛ المجموع ", "SALAIRE", "."),
        ),
        "email": (
            ("مرحبا، أنا ", "PERSONNE", "، راسلوني على ", "EMAIL", " أو اتصلوا بـ ",
             "TELEPHONE", ". عنوان IP تجريبي ", "ADRESSE_IP", "؛ ", "API_KEY", "."),
            ("رسالة من ", "PERSONNE", " (", "EMAIL", ")، الهاتف ", "TELEPHONE",
             "، عنوان الشبكة المحجوز للأمثلة ", "ADRESSE_IP", "؛ مفتاح وهمي ", "API_KEY", "."),
        ),
        "cv": (
            ("السيرة الذاتية لـ ", "PERSONNE", "، الهاتف ", "TELEPHONE", "، البريد ",
             "EMAIL", "، العنوان ", "ADRESSE", "، تاريخ الميلاد ", "DATE_NAISSANCE",
             "، الراتب المطلوب ", "SALAIRE", "."),
            ("الملف المهني: ", "PERSONNE", "، من مواليد ", "DATE_NAISSANCE",
             "، للتواصل ", "TELEPHONE", " / ", "EMAIL", "، السكن ", "ADRESSE",
             "، الأجر ", "SALAIRE", "."),
        ),
        "attestation": (
            ("شهادة تجريبية باسم ", "PERSONNE", "، البطاقة ", "CIN", "، جواز السفر ",
             "PASSEPORT", "، ICE المشغل ", "ICE", "، علامة المفتاح ", "CLE_PRIVEE", "."),
            ("نشهد أن ", "PERSONNE", " (بطاقة ", "CIN", "، جواز ", "PASSEPORT",
             ") يعمل لدى ICE ", "ICE", "؛ مفتاح تجريبي ", "CLE_PRIVEE", "."),
        ),
    },
    "en": {
        "contrat": (
            ("Fictional employment contract for ", "PERSONNE", ", CIN ", "CIN",
             ", birth date: ", "DATE_NAISSANCE", "\nAddress: ", "ADRESSE",
             "\nRegistration plate: ", "PLAQUE_MAROC", "\nSalary: ", "SALAIRE", "."),
            ("This test agreement concerns ", "PERSONNE", " (CIN ", "CIN", "), birth date: ",
             "DATE_NAISSANCE", "\nAddress: ", "ADRESSE", "\nRegistration plate: ", "PLAQUE_MAROC",
             "\nSalary: ", "SALAIRE", "."),
        ),
        "facture": (
            ("Sample invoice issued by ", "PERSONNE", " (ICE ", "ICE", "). RIB ", "RIB",
             "; IBAN ", "IBAN", ". Contact ", "EMAIL", ". Test card ", "CARTE_BANCAIRE",
             ". Salary: ", "SALAIRE", "."),
            ("Customer ", "PERSONNE", " (ICE ", "ICE", ") pays through RIB ", "RIB",
             " / IBAN ", "IBAN", ". Receipt sent to ", "EMAIL", ". Fake card ",
             "CARTE_BANCAIRE", "; Salary: ", "SALAIRE", "."),
        ),
        "email": (
            ("Hello, this is ", "PERSONNE", ". Write to ", "EMAIL", " or call ",
             "TELEPHONE", ". Documentation IP ", "ADRESSE_IP", ". Fake API key ", "API_KEY", "."),
            ("Message from ", "PERSONNE", " (", "EMAIL", "): callback ", "TELEPHONE",
             ". Reserved example IP ", "ADRESSE_IP", "; ", "API_KEY", "."),
        ),
        "cv": (
            ("Resume for ", "PERSONNE", ". Phone ", "TELEPHONE", "; email ", "EMAIL",
             "\nAddress: ", "ADRESSE", "\nBirth date: ", "DATE_NAISSANCE", "\nSalary: ",
             "SALAIRE", "."),
            ("Professional profile: ", "PERSONNE", ", birth date: ", "DATE_NAISSANCE",
             ". Contact ", "TELEPHONE", " / ", "EMAIL", "\nAddress: ", "ADRESSE",
             "\nSalary: ", "SALAIRE", "."),
        ),
        "attestation": (
            ("Fictional certificate for ", "PERSONNE", ", CIN ", "CIN", ", passport ",
             "PASSEPORT", ", employer ICE ", "ICE", ". Key marker ", "CLE_PRIVEE", "."),
            ("We certify that ", "PERSONNE", " (CIN ", "CIN", ", passport ", "PASSEPORT",
             ") works for ICE ", "ICE", ". Placeholder key ", "CLE_PRIVEE", "."),
        ),
    },
}


def render_document(template: tuple, values: dict[str, str]) -> tuple[str, list[dict]]:
    text_parts = []
    entities = []
    position = 0
    for part in template:
        if part in values:
            value = values[part]
            text_parts.append(value)
            entities.append({
                "start": position,
                "end": position + len(value),
                "label": part,
            })
            position += len(value)
        else:
            text_parts.append(part)
            position += len(part)
    return "".join(text_parts), entities


def make_synthetic_documents(count: int, seed: int) -> list[dict]:
    values_generator = MoroccanSyntheticValues(seed)
    documents = []
    for index in range(count):
        language = LANGUAGES[index % len(LANGUAGES)]
        kind = KINDS[(index // len(LANGUAGES)) % len(KINDS)]
        variant = (index // (len(LANGUAGES) * len(KINDS))) % 2
        sequence = index + 1
        values = values_generator.for_document(sequence, language)
        template = LITERALS[language][kind][variant]
        text, entities = render_document(template, values)
        documents.append(labeled_document(
            text,
            entities,
            document_id=f"synthetic-{sequence:06d}",
            template_id=f"{language}:{kind}:v{variant + 1}",
            language=language,
        ))
    return documents


def load_corrections(path: Path) -> list[dict]:
    corrections = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        source_record = json.loads(line)
        if source_record.get("source") != "human_correction":
            raise ValueError(f"Correction non synthétique à la ligne {line_number}")
        record = labeled_document(
            source_record["text"],
            source_record["entities"],
            document_id=source_record["document_id"],
            template_id=source_record["template_id"],
            language=source_record.get("language", "und"),
            source="human_correction",
        )
        if (
            record["tokens"] != source_record.get("tokens")
            or record["ner_tags"] != source_record.get("ner_tags")
        ):
            raise ValueError(f"Tags BIO incohérents à la ligne {line_number}")
        corrections.append(record)
    return corrections


def parse_public_corpus(path: Path, license_name: str, attribution: str) -> list[dict]:
    if not license_name.strip() or not attribution.strip():
        raise ValueError("La licence et l'attribution du corpus public sont obligatoires")

    sentences = []
    examples = []

    def flush_sentence() -> None:
        if not sentences:
            return
        tokens = [token for token, _ in sentences]
        tags = [tag for _, tag in sentences]
        text = " ".join(tokens)
        annotations = []
        cursor = 0
        active_start = None
        active_type = None
        for token, tag in zip(tokens, tags):
            start = cursor
            end = start + len(token)
            prefix, _, raw_type = tag.partition("-")
            entity_type = None
            if raw_type.upper() in {"PER", "PERSON", "PERSONNE"}:
                entity_type = "PERSONNE"
            if entity_type is None:
                if active_type:
                    annotations.append({"start": active_start, "end": cursor - 1, "label": active_type})
                active_start = None
                active_type = None
            elif prefix.upper() == "I" and active_type == entity_type:
                pass
            else:
                if active_type:
                    annotations.append({"start": active_start, "end": cursor - 1, "label": active_type})
                active_start = start
                active_type = entity_type
            cursor = end + 1
        if active_type:
            annotations.append({"start": active_start, "end": len(text), "label": active_type})

        source_hash = hashlib.sha256(
            f"{path.name}:{len(examples)}:{text}".encode("utf-8")
        ).hexdigest()[:16]
        template_hash = hashlib.sha256(" ".join(text.casefold().split()).encode("utf-8")).hexdigest()
        examples.append(labeled_document(
            text,
            annotations,
            document_id=f"public-{source_hash}",
            template_id=f"public-template:{template_hash}",
            language="und",
            source="public",
            source_license=license_name.strip(),
            source_attribution=attribution.strip(),
        ))
        sentences.clear()

    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("-DOCSTART-"):
            flush_sentence()
            continue
        fields = stripped.split()
        if fields and all("|" in field for field in fields):
            flush_sentence()
            for item in fields:
                components = item.rsplit("|", 2)
                if len(components) == 3:
                    sentences.append((components[0], components[-1]))
                else:
                    sentences.append((components[0], "O"))
            flush_sentence()
            continue
        if len(fields) >= 2:
            sentences.append((fields[0], fields[-1]))
            continue
        flush_sentence()

    flush_sentence()
    return examples


def split_by_template(documents: list[dict], seed: int) -> dict[str, list[dict]]:
    groups = defaultdict(list)
    for document in documents:
        groups[document["template_id"]].append(document)
    if len(groups) < 3:
        raise ValueError("Au moins trois gabarits distincts sont nécessaires pour les splits")

    randomizer = random.Random(seed)
    group_items = list(groups.items())
    randomizer.shuffle(group_items)
    group_items.sort(key=lambda item: len(item[1]), reverse=True)
    splits = {"train": [], "validation": [], "test": []}
    proportions = {"train": 0.70, "validation": 0.15, "test": 0.15}
    targets = {name: len(documents) * ratio for name, ratio in proportions.items()}
    for _, group_documents in group_items:
        selected = max(
            splits,
            key=lambda name: (targets[name] - len(splits[name]), randomizer.random()),
        )
        splits[selected].extend(group_documents)

    template_sets = {
        name: {document["template_id"] for document in group}
        for name, group in splits.items()
    }
    if (
        template_sets["train"] & template_sets["validation"]
        or template_sets["train"] & template_sets["test"]
        or template_sets["validation"] & template_sets["test"]
    ):
        raise AssertionError("Un gabarit a été partagé entre plusieurs splits")
    return splits


def write_dataset(documents: list[dict], output: Path, seed: int) -> dict[str, int]:
    splits = split_by_template(documents, seed)
    output.mkdir(parents=True, exist_ok=True)
    for split_name, split_documents in splits.items():
        with (output / f"{split_name}.jsonl").open("w", encoding="utf-8") as stream:
            for document in split_documents:
                stream.write(json.dumps(document, ensure_ascii=False) + "\n")
    counts = {name: len(items) for name, items in splits.items()}
    manifest = {
        "format_version": 1,
        "seed": seed,
        "document_count": len(documents),
        "split_counts": counts,
        "template_ids_by_split": {
            name: sorted({item["template_id"] for item in items})
            for name, items in splits.items()
        },
        "public_document_count": sum(item["source"] == "public" for item in documents),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Générer un dataset NER marocain synthétique")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output", type=Path, default=Path("data/ner/dataset"))
    parser.add_argument("--public-corpus", type=Path)
    parser.add_argument("--public-license")
    parser.add_argument("--public-attribution")
    parser.add_argument("--corrections", type=Path)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count doit être supérieur à zéro")

    documents = make_synthetic_documents(args.count, args.seed)
    if args.public_corpus:
        if not args.public_license or not args.public_attribution:
            parser.error("--public-corpus exige --public-license et --public-attribution")
        documents.extend(parse_public_corpus(
            args.public_corpus,
            args.public_license,
            args.public_attribution,
        ))
    elif args.public_license or args.public_attribution:
        parser.error("--public-license et --public-attribution exigent --public-corpus")
    if args.corrections:
        documents.extend(load_corrections(args.corrections))

    counts = write_dataset(documents, args.output, args.seed)
    print(
        f"Documents: {len(documents)} "
        f"(synthétiques: {args.count}, publics: {len(documents) - args.count})"
    )
    print("Splits: " + ", ".join(f"{name}={count}" for name, count in counts.items()))
    print(f"Fichiers: {args.output.resolve()}")


if __name__ == "__main__":
    main()
