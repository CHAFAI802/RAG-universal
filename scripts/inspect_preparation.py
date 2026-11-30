#!/usr/bin/env python3

import argparse
import sys
from dataclasses import asdict, is_dataclass
from pathlib import Path
from pprint import pprint
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.database import SessionLocal
from app.modules.ingestion.models import Ingestion
from app.modules.ingestion.services import IngestionService
from app.modules.extraction import ExtractionManager
from app.modules.preparation.manager import (
    PreparationManager,
    PreparationRejectedError,
)


def print_section(title: str) -> None:
    print("\n" + "=" * 100)
    print(title)
    print("=" * 100)


def print_value(value) -> None:
    if is_dataclass(value):
        pprint(asdict(value), sort_dicts=False, width=120)
    else:
        pprint(value, sort_dicts=False, width=120)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspecter le résultat réel de l'extraction et de la préparation."
    )
    parser.add_argument(
        "--ingestion-id",
        required=True,
        help="Identifiant UUID de l'ingestion déjà reçue.",
    )
    args = parser.parse_args()

    try:
        ingestion_id = UUID(args.ingestion_id)
    except ValueError:
        parser.error("--ingestion-id doit être un UUID valide.")

    with SessionLocal() as session:
        ingestion = session.get(Ingestion, ingestion_id)

        if ingestion is None:
            print(f"ERREUR : ingestion introuvable : {ingestion_id}")
            return 1

        print_section("1. INGESTION")
        print(f"ID             : {ingestion.ingestion_id}")
        print(f"Nom            : {ingestion.document_name}")
        print(f"Statut         : {ingestion.status}")
        print(f"Identity       : {ingestion.identity_id}")
        print(f"User           : {ingestion.user_id}")
        print(f"Taille         : {ingestion.size_bytes} octets")
        print(f"Checksum SHA256 : {ingestion.checksum_sha256}")
        print(f"Storage path   : {ingestion.storage_path}")

        service = IngestionService(session)

        try:
            source_path = service.get_source_path(ingestion=ingestion)
        except Exception as exc:
            print_section("ERREUR DE RÉCUPÉRATION DU FICHIER")
            print(f"{type(exc).__name__}: {exc}")
            return 1

        print(f"Fichier original : {source_path}")
        print(f"Fichier présent  : {source_path.is_file()}")

        print_section("2. EXTRACTION")
        try:
            document = ExtractionManager().extract(source_path)
        except Exception as exc:
            print(f"ÉCHEC EXTRACTION : {type(exc).__name__}: {exc}")
            return 1

        print(f"Format source : {document.source_format}")
        print(f"Longueur      : {len(document.text)} caractères")
        print("\nCONTENU EXTRAIT :")
        print("-" * 100)
        print(document.text)
        print("-" * 100)

        print_section("STRUCTURE EXTRAITE")
        print_value(document)

        print_section("3. PRÉPARATION")
        try:
            result = PreparationManager().prepare(
                document,
                document.source_format or "",
            )
        except PreparationRejectedError as exc:
            result = exc.result
            print("ATTENTION : la validation a rejeté le document.")
            print("Le rapport détaillé reste disponible ci-dessous.")
        except Exception as exc:
            print(f"ÉCHEC PRÉPARATION : {type(exc).__name__}: {exc}")
            return 1

        print_section("4. CONTENU NETTOYÉ")
        print(result.cleaned_content)

        print_section("5. STRUCTURE APRÈS NETTOYAGE")
        print_value(result.cleaned_document)

        print_section("6. CONTENU NORMALISÉ — RÉSULTAT PRÉPARÉ")
        print(result.normalized_content)

        print_section("7. STRUCTURE NORMALISÉE")
        print_value(result.normalized_document)

        print_section("8. TRANSFORMATIONS APPLIQUÉES")
        print(f"Nombre de transformations : {len(result.transformations)}")
        for index, transformation in enumerate(result.transformations, 1):
            print(f"\n--- Transformation {index} ---")
            print_value(transformation)

        print_section("9. ANOMALIES ET ARTEFACTS DÉTECTÉS")
        print(f"Nombre de constats : {len(result.artifact_findings)}")
        for index, finding in enumerate(result.artifact_findings, 1):
            print(f"\n--- Constat {index} ---")
            print_value(finding)

        print_section("10. VALIDATION QUALITÉ")
        print_value(result.validation)

        print_section("11. VERSIONS DES COMPOSANTS")
        print(f"Version des règles : {result.rules_version}")
        for name, version in result.component_versions:
            print(f"{name}: {version}")

        print_section("12. SYNTHÈSE")
        validation = result.validation
        print(f"Validation valide       : {validation.valid}")
        print(f"Caractères extraits     : {len(result.original_extracted_content)}")
        print(f"Caractères nettoyés     : {len(result.cleaned_content)}")
        print(f"Caractères normalisés   : {len(result.normalized_content)}")
        print(f"Transformations         : {len(result.transformations)}")
        print(f"Constats d'artefacts    : {len(result.artifact_findings)}")

        print("\nAucune modification de l'ingestion ou de son fichier original.")
        print("Aucun résultat de préparation n'a été persisté par ce script.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
