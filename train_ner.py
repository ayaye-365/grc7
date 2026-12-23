import argparse
import json
from pathlib import Path

from ner_data import BIO_LABELS, ENTITY_TYPES


TARGET_RECALL = {
    "CIN": 0.99,
    "ICE": 0.99,
    "RIB": 0.99,
    "PERSONNE": 0.95,
}


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
    if not records:
        raise ValueError(f"Split vide: {path}")
    for record in records:
        if len(record["tokens"]) != len(record["ner_tags"]):
            raise ValueError(f"Nombre de tokens/tags incohérent dans {path}")
        unknown = set(record["ner_tags"]) - set(BIO_LABELS)
        if unknown:
            raise ValueError(f"Tags BIO inconnus dans {path}: {sorted(unknown)}")
    return records


def evaluate(model, data_loader, device, id_to_label, classification_report, iob2):
    import torch

    model.eval()
    expected = []
    predicted = []
    with torch.no_grad():
        for batch in data_loader:
            labels = batch.pop("labels")
            batch = {key: value.to(device) for key, value in batch.items()}
            logits = model(**batch).logits.argmax(dim=-1).cpu().tolist()
            for gold_row, predicted_row in zip(labels.tolist(), logits):
                gold_sequence = []
                predicted_sequence = []
                for gold_id, predicted_id in zip(gold_row, predicted_row):
                    if gold_id == -100:
                        continue
                    gold_sequence.append(id_to_label[gold_id])
                    predicted_sequence.append(id_to_label[predicted_id])
                expected.append(gold_sequence)
                predicted.append(predicted_sequence)

    report = classification_report(
        expected,
        predicted,
        output_dict=True,
        zero_division=0,
        mode="strict",
        scheme=iob2,
    )
    return {
        entity_type: {
            "precision": float(report.get(entity_type, {}).get("precision", 0.0)),
            "recall": float(report.get(entity_type, {}).get("recall", 0.0)),
            "f1": float(report.get(entity_type, {}).get("f1-score", 0.0)),
            "support": int(report.get(entity_type, {}).get("support", 0)),
        }
        for entity_type in ENTITY_TYPES
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Entraîner et évaluer le NER local GRC7")
    parser.add_argument("--data", type=Path, default=Path("data/ner/dataset"))
    parser.add_argument("--base-model", default="xlm-roberta-base")
    parser.add_argument("--output", type=Path, default=Path("models/grc7-ner"))
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=2e-5)
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--allow-synthetic-only",
        action="store_true",
        help="Autoriser un essai explicitement synthétique sans corpus public",
    )
    parser.add_argument(
        "--allow-model-download",
        action="store_true",
        help="Autoriser le téléchargement local des poids pré-entraînés manquants",
    )
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.max_length < 16:
        parser.error("epochs, batch-size et max-length doivent être positifs")

    try:
        import torch
        from seqeval.metrics import classification_report
        from seqeval.scheme import IOB2
        from transformers import (
            AutoModelForTokenClassification,
            AutoTokenizer,
            DataCollatorForTokenClassification,
        )
    except ImportError as exc:
        raise SystemExit(
            "Dépendances manquantes. Installez requirements.txt dans l'environnement local."
        ) from exc

    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    splits = {
        name: read_jsonl(args.data / f"{name}.jsonl")
        for name in ("train", "validation", "test")
    }
    public_count = sum(
        record.get("source") == "public"
        for records in splits.values()
        for record in records
    )
    print(f"Exemples publics sous licence déclarée: {public_count}")
    if not public_count and not args.allow_synthetic_only:
        raise SystemExit(
            "Aucun exemple public. Ajoutez un corpus licencié avec "
            "generate_dataset.py ou utilisez --allow-synthetic-only pour un smoke test."
        )
    label_to_id = {label: index for index, label in enumerate(BIO_LABELS)}
    id_to_label = {index: label for label, index in label_to_id.items()}
    local_only = not args.allow_model_download
    tokenizer = AutoTokenizer.from_pretrained(
        args.base_model,
        use_fast=True,
        local_files_only=local_only,
    )
    if not tokenizer.is_fast:
        raise SystemExit("Un tokenizer rapide est requis pour aligner les offsets BIO.")
    model = AutoModelForTokenClassification.from_pretrained(
        args.base_model,
        num_labels=len(BIO_LABELS),
        id2label=id_to_label,
        label2id=label_to_id,
        local_files_only=local_only,
    )

    class TokenDataset(torch.utils.data.Dataset):
        def __init__(self, records):
            self.features = []
            for record in records:
                encoding = tokenizer(
                    record["tokens"],
                    is_split_into_words=True,
                    truncation=True,
                    max_length=args.max_length,
                )
                word_ids = encoding.word_ids()
                aligned_labels = []
                previous_word = None
                for word_id in word_ids:
                    if word_id is None:
                        aligned_labels.append(-100)
                    elif word_id != previous_word:
                        aligned_labels.append(label_to_id[record["ner_tags"][word_id]])
                    else:
                        word_label = record["ner_tags"][word_id]
                        if word_label.startswith("B-"):
                            word_label = "I-" + word_label[2:]
                        aligned_labels.append(label_to_id[word_label])
                    previous_word = word_id
                feature = dict(encoding)
                feature["labels"] = aligned_labels
                self.features.append(feature)

        def __len__(self):
            return len(self.features)

        def __getitem__(self, index):
            return self.features[index]

    collator = DataCollatorForTokenClassification(tokenizer)
    loaders = {
        name: torch.utils.data.DataLoader(
            TokenDataset(records),
            batch_size=args.batch_size,
            shuffle=(name == "train"),
            collate_fn=collator,
        )
        for name, records in splits.items()
    }
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    best_f1 = -1.0

    for epoch in range(args.epochs):
        model.train()
        total_loss = 0.0
        for batch in loaders["train"]:
            batch = {key: value.to(device) for key, value in batch.items()}
            optimizer.zero_grad()
            loss = model(**batch).loss
            loss.backward()
            optimizer.step()
            total_loss += float(loss.detach().cpu())

        metrics = evaluate(
            model,
            loaders["validation"],
            device,
            id_to_label,
            classification_report,
            IOB2,
        )
        average_f1 = sum(item["f1"] for item in metrics.values()) / len(metrics)
        print(
            f"Époque {epoch + 1}/{args.epochs} — "
            f"loss={total_loss / len(loaders['train']):.4f}, "
            f"F1 validation (macro catégories)={average_f1:.4f}"
        )
        if average_f1 > best_f1:
            best_f1 = average_f1
            args.output.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(args.output)
            tokenizer.save_pretrained(args.output)

    model = AutoModelForTokenClassification.from_pretrained(
        args.output,
        local_files_only=True,
    ).to(device)
    test_metrics = evaluate(
        model,
        loaders["test"],
        device,
        id_to_label,
        classification_report,
        IOB2,
    )
    print("\nRésultats par catégorie — test (seqeval)")
    print(f"{'Catégorie':<20} {'Précision':>10} {'Rappel':>10} {'F1':>10} {'Support':>10}")
    for entity_type, metrics in test_metrics.items():
        print(
            f"{entity_type:<20} {metrics['precision']:>9.1%} "
            f"{metrics['recall']:>9.1%} {metrics['f1']:>9.1%} "
            f"{metrics['support']:>10}"
        )
    unmet = [
        entity_type
        for entity_type, target in TARGET_RECALL.items()
        if test_metrics[entity_type]["recall"] < target
    ]
    if unmet:
        print("Seuils de rappel non atteints: " + ", ".join(unmet))
    else:
        print("Tous les seuils de rappel configurés sont atteints.")

    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "test_metrics.json").write_text(
        json.dumps(test_metrics, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
