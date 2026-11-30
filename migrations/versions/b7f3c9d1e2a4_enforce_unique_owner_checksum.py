"""enforce unique owner checksum

Revision ID: b7f3c9d1e2a4
Revises: 4c9e2b7a1d3f
Create Date: 2026-11-27 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b7f3c9d1e2a4"
down_revision: Union[str, Sequence[str], None] = "4c9e2b7a1d3f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_duplicates() -> list[tuple[str, str, str, int]]:
    rows = op.get_bind().execute(
        sa.text(
            """
            SELECT identity_id, user_id, checksum_sha256, COUNT(*) AS occurrences
            FROM ingestions
            WHERE checksum_sha256 IS NOT NULL
            GROUP BY identity_id, user_id, checksum_sha256
            HAVING COUNT(*) > 1
            ORDER BY identity_id, user_id, checksum_sha256
            """
        )
    ).fetchall()

    return [
        (str(identity_id), str(user_id), checksum, occurrences)
        for identity_id, user_id, checksum, occurrences in rows
    ]


def upgrade() -> None:
    """Replace the redundant non-unique index with a UNIQUE constraint.

    La migration refuse de s'appliquer si des doublons existent déjà. Aucune
    ingestion n'est supprimée automatiquement : la résolution des doublons
    historiques reste une décision manuelle.
    """

    duplicates = _existing_duplicates()
    if duplicates:
        details = "; ".join(
            f"identity={identity_id} user={user_id} "
            f"checksum={checksum} occurrences={occurrences}"
            for identity_id, user_id, checksum, occurrences in duplicates[:10]
        )
        raise RuntimeError(
            "Impossible de créer uq_ingestions_owner_checksum : "
            f"{len(duplicates)} groupe(s) de doublons existent déjà. "
            f"Aucune donnée n'a été supprimée. Détails : {details}"
        )

    # L'index non unique est devenu redondant avec la contrainte UNIQUE.
    op.drop_index(
        "ix_ingestions_owner_checksum",
        table_name="ingestions",
    )

    # PostgreSQL autorise plusieurs NULL : les lignes PENDING sans checksum
    # restent donc compatibles avec cette contrainte.
    op.create_unique_constraint(
        "uq_ingestions_owner_checksum",
        "ingestions",
        ["identity_id", "user_id", "checksum_sha256"],
    )


def downgrade() -> None:
    """Restore the former non-unique lookup index."""

    op.drop_constraint(
        "uq_ingestions_owner_checksum",
        "ingestions",
        type_="unique",
    )
    op.create_index(
        "ix_ingestions_owner_checksum",
        "ingestions",
        ["identity_id", "user_id", "checksum_sha256"],
        unique=False,
    )
