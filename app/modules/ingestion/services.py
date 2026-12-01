import asyncio
import logging
import re
import tempfile
from collections.abc import AsyncIterable
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.core.config import settings
from app.modules.ingestion.dependencies import AuthenticatedUser
from app.modules.extraction import ExtractionManager
from app.modules.preparation.manager import (
    PreparationManager,
    PreparationResult,
)
from app.modules.ingestion.file_validation import (
    ContentValidationError,
    FilenameRejectedError,
    UnsupportedExtensionError,
    allowed_extensions_from_config,
    sanitize_filename,
)
from app.modules.ingestion.models import Ingestion, IngestionStatus
from app.modules.ingestion.storage import (
    EmptyFileError,
    FileTooLargeError,
    StagedOriginal,
    StoragePathError,
    StoredOriginal,
    TemporaryStorage,
)


logger = logging.getLogger(__name__)

SOURCE_TYPE_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")
SPOOL_MEMORY_LIMIT_BYTES = 1024 * 1024


class AttemptState(str, Enum):
    RECEIVED = "RECEIVED"
    NOT_RECEIVED = "NOT_RECEIVED"
    INDETERMINATE = "INDETERMINATE"


def is_owner_checksum_violation(exc: IntegrityError) -> bool:
    constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    if constraint_name == "uq_ingestions_owner_checksum":
        return True

    return (
        "UNIQUE constraint failed: "
        "ingestions.identity_id, ingestions.user_id, ingestions.checksum_sha256"
        in str(exc.orig)
    )


class IngestionNotFoundError(Exception):
    """L'ingestion n'existe pas pour l'utilisateur authentifié."""


class IngestionConflictError(Exception):
    """L'état de l'ingestion n'autorise pas une nouvelle réception."""


class IngestionReceiveError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        ingestion_id: UUID,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.ingestion_id = ingestion_id


class IngestionService:
    def __init__(self, session: Session):
        self.session = session
        self.storage = TemporaryStorage(
            settings.INGESTION_TEMP_STORAGE_PATH,
            max_file_size_bytes=settings.INGESTION_MAX_FILE_SIZE_BYTES,
            allowed_extensions=allowed_extensions_from_config(
                settings.INGESTION_ALLOWED_EXTENSIONS
            ),
        )

    def create_ingestion(
        self,
        *,
        authenticated_user: AuthenticatedUser,
        document_name: str,
        source_type: str,
        source_identifier: str | None = None,
    ) -> Ingestion:
        normalized_source_type = source_type.strip().upper()
        if not SOURCE_TYPE_PATTERN.fullmatch(normalized_source_type):
            raise ValueError("Le type de source est invalide.")

        safe_name = sanitize_filename(
            document_name,
            allowed_extensions=self.storage.allowed_extensions,
        )
        self._validate_source_identifier(
            source_type=normalized_source_type,
            source_identifier=source_identifier,
        )

        ingestion = Ingestion(
            identity_id=authenticated_user.identity.identity_id,
            user_id=authenticated_user.user.user_id,
            source_type=normalized_source_type,
            source_identifier=source_identifier,
            document_name=safe_name,
        )
        self.session.add(ingestion)
        try:
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return ingestion

    async def receive_stream(
        self,
        *,
        ingestion_id: UUID,
        authenticated_user: AuthenticatedUser,
        chunks: AsyncIterable[bytes],
    ) -> Ingestion:
        ingestion = self.get_owned_ingestion(
            ingestion_id=ingestion_id,
            authenticated_user=authenticated_user,
            lock=True,
        )
        if ingestion.status in {
            IngestionStatus.RECEIVING,
            IngestionStatus.RECEIVED,
        }:
            raise IngestionConflictError

        ingestion.status = IngestionStatus.RECEIVING
        ingestion.error_code = None
        ingestion.error_message = None
        self.session.commit()

        try:
            with tempfile.SpooledTemporaryFile(
                max_size=SPOOL_MEMORY_LIMIT_BYTES,
                mode="w+b",
            ) as spool:
                total = 0
                async for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise OSError("Le flux de transfert est invalide.")

                    total += len(chunk)
                    if total > settings.INGESTION_MAX_FILE_SIZE_BYTES:
                        raise FileTooLargeError(
                            "Le document dépasse la taille maximale autorisée."
                        )
                    spool.write(chunk)

                if total == 0:
                    raise EmptyFileError("Le document transmis est vide.")

                spool.seek(0)
                stored = await run_in_threadpool(
                    self.storage.save_stream,
                    identity_id=ingestion.identity_id,
                    user_id=ingestion.user_id,
                    ingestion_id=ingestion.ingestion_id,
                    filename=ingestion.document_name,
                    stream=spool,
                )
        except asyncio.CancelledError:
            self._mark_failed(
                ingestion,
                code="transfer_interrupted",
                message="Le transfert du document a été interrompu.",
            )
            raise
        except FileTooLargeError as exc:
            self._mark_failed(
                ingestion,
                code="file_too_large",
                message="Le document dépasse la taille maximale autorisée.",
            )
            raise IngestionReceiveError(
                status_code=413,
                code="file_too_large",
                message="Le document dépasse la taille maximale autorisée.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except EmptyFileError as exc:
            self._mark_failed(
                ingestion,
                code="empty_file",
                message="Le document transmis est vide.",
            )
            raise IngestionReceiveError(
                status_code=422,
                code="empty_file",
                message="Le document transmis est vide.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except ContentValidationError as exc:
            logger.exception(
                "Échec validation contenu : ingestion_id=%s, filename=%s, cause=%s",
                ingestion.ingestion_id,
                ingestion.document_name,
                exc,
            )
            self._mark_failed(
                ingestion,
                code="invalid_content",
                message="Le contenu ne correspond pas au format annoncé.",
            )
            raise IngestionReceiveError(
                status_code=422,
                code="invalid_content",
                message="Le contenu ne correspond pas au format annoncé.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except StoragePathError as exc:
            self._mark_failed(
                ingestion,
                code="storage_conflict",
                message="Le document ne peut pas être enregistré à cet emplacement.",
            )
            raise IngestionReceiveError(
                status_code=409,
                code="storage_conflict",
                message="Le document ne peut pas être enregistré à cet emplacement.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except ClientDisconnect as exc:
            self._mark_failed(
                ingestion,
                code="transfer_interrupted",
                message="Le transfert du document a été interrompu.",
            )
            raise IngestionReceiveError(
                status_code=400,
                code="transfer_interrupted",
                message="Le transfert du document a été interrompu.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except (FilenameRejectedError, UnsupportedExtensionError) as exc:
            self._mark_failed(
                ingestion,
                code="invalid_document",
                message="Le document ne peut pas être accepté.",
            )
            raise IngestionReceiveError(
                status_code=422,
                code="invalid_document",
                message="Le document ne peut pas être accepté.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except OSError as exc:
            logger.exception(
                "Ingestion %s failed during temporary storage.",
                ingestion.ingestion_id,
            )
            self._mark_failed(
                ingestion,
                code="storage_error",
                message="Une erreur empêche l'enregistrement temporaire.",
            )
            raise IngestionReceiveError(
                status_code=503,
                code="storage_error",
                message="Une erreur empêche l'enregistrement temporaire.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc
        except Exception as exc:
            logger.exception(
                "Unexpected ingestion failure for %s.",
                ingestion.ingestion_id,
            )
            self._mark_failed(
                ingestion,
                code="internal_error",
                message="Une erreur empêche la réception du document.",
            )
            raise IngestionReceiveError(
                status_code=500,
                code="internal_error",
                message="Une erreur empêche la réception du document.",
                ingestion_id=ingestion.ingestion_id,
            ) from exc

        if self._find_duplicate(
            ingestion_id=ingestion.ingestion_id,
            identity_id=ingestion.identity_id,
            user_id=ingestion.user_id,
            checksum_sha256=stored.checksum_sha256,
        ) is not None:
            if self._delete_attempt(ingestion_id=ingestion.ingestion_id):
                try:
                    stored.absolute_path.unlink(missing_ok=True)
                except OSError:
                    logger.exception(
                        "Could not remove rejected duplicate file %s.",
                        stored.absolute_path,
                    )
            raise IngestionReceiveError(
                status_code=409,
                code="duplicate_document",
                message="Un document identique a déjà été reçu.",
                ingestion_id=ingestion.ingestion_id,
            )

        try:
            if not self._mark_received(ingestion, stored):
                raise IngestionConflictError
            self.session.commit()
        except IngestionConflictError:
            raise
        except IntegrityError as exc:
            self.session.rollback()
            if is_owner_checksum_violation(exc):
                if self._delete_attempt(ingestion_id=ingestion.ingestion_id):
                    try:
                        stored.absolute_path.unlink(missing_ok=True)
                    except OSError:
                        logger.exception(
                            "Could not remove rejected duplicate file %s.",
                            stored.absolute_path,
                        )
                raise IngestionReceiveError(
                    status_code=409,
                    code="duplicate_document",
                    message="Un document identique a déjà été reçu.",
                    ingestion_id=ingestion.ingestion_id,
                ) from exc

            state = self._resolve_attempt_state(
                ingestion_id=ingestion.ingestion_id,
                checksum_sha256=stored.checksum_sha256,
                stored=stored,
            )
            if state != AttemptState.RECEIVED:
                if state == AttemptState.NOT_RECEIVED and self._mark_failed(
                    ingestion,
                    code="internal_error",
                    message="Une erreur empêche la réception du document.",
                ):
                    try:
                        stored.absolute_path.unlink(missing_ok=True)
                    except OSError:
                        logger.exception(
                            "Could not remove unaccepted ingestion file %s.",
                            stored.absolute_path,
                        )
                raise IngestionReceiveError(
                    status_code=500,
                    code="internal_error",
                    message="Une erreur empêche la réception du document.",
                    ingestion_id=ingestion.ingestion_id,
                ) from exc
        except Exception as exc:
            self.session.rollback()
            state = self._resolve_attempt_state(
                ingestion_id=ingestion.ingestion_id,
                checksum_sha256=stored.checksum_sha256,
                stored=stored,
            )
            if state != AttemptState.RECEIVED:
                if state == AttemptState.NOT_RECEIVED and self._mark_failed(
                    ingestion,
                    code="internal_error",
                    message="Une erreur empêche la réception du document.",
                ):
                    try:
                        stored.absolute_path.unlink(missing_ok=True)
                    except OSError:
                        logger.exception(
                            "Could not remove unaccepted ingestion file %s.",
                            stored.absolute_path,
                        )
                raise IngestionReceiveError(
                    status_code=500,
                    code="internal_error",
                    message="Une erreur empêche la réception du document.",
                    ingestion_id=ingestion.ingestion_id,
                ) from exc

        persisted = self.session.get(Ingestion, ingestion.ingestion_id)

        if persisted is None:
            raise IngestionReceiveError(
                status_code=500,
                code="internal_error",
                message="Une erreur empêche la réception du document.",
                ingestion_id=ingestion_id,
            )

        ingestion = persisted

        try:
            preparation_result = self.prepare_nettoyage(
                ingestion_id=ingestion.ingestion_id,
                authenticated_user=authenticated_user,
            )
            pages = preparation_result.normalized_content.split("\f")

            if len(pages) >= 4:
                logger.warning(
                    "\n========== NORMALIZED PAGE 4 ==========\n"
                    "INGESTION_ID=%s\n%s\n"
                    "========== END NORMALIZED PAGE 4 ==========",
                    ingestion.ingestion_id,
                    pages[3],
                )
            else:
                logger.warning(
                    "NORMALIZED_PAGE_4_NOT_FOUND ingestion_id=%s page_count=%s",
                    ingestion.ingestion_id,
                    len(pages),
                )
        except Exception:
            logger.exception(
                "PREPARATION_FAILED ingestion_id=%s",
                ingestion.ingestion_id,
            )
            raise

        return ingestion

    def _find_duplicate(
        self,
        *,
        ingestion_id: UUID,
        identity_id: UUID,
        user_id: UUID,
        checksum_sha256: str,
    ) -> Ingestion | None:
        return self.session.scalar(
            select(Ingestion).where(
                Ingestion.ingestion_id != ingestion_id,
                Ingestion.identity_id == identity_id,
                Ingestion.user_id == user_id,
                Ingestion.status == IngestionStatus.RECEIVED,
                Ingestion.checksum_sha256 == checksum_sha256,
            )
        )

    def get_owned_ingestion(
        self,
        *,
        ingestion_id: UUID,
        authenticated_user: AuthenticatedUser,
        lock: bool = False,
    ) -> Ingestion:
        statement = select(Ingestion).where(
            Ingestion.ingestion_id == ingestion_id,
            Ingestion.identity_id == authenticated_user.identity.identity_id,
            Ingestion.user_id == authenticated_user.user.user_id,
        )
        if lock:
            statement = statement.with_for_update()

        ingestion = self.session.scalar(statement)
        if ingestion is None:
            raise IngestionNotFoundError
        return ingestion

    def list_owned_ingestions(
        self,
        *,
        authenticated_user: AuthenticatedUser,
        limit: int,
        offset: int,
    ) -> list[Ingestion]:
        statement = (
            select(Ingestion)
            .where(
                Ingestion.identity_id == authenticated_user.identity.identity_id,
                Ingestion.user_id == authenticated_user.user.user_id,
            )
            .order_by(Ingestion.created_at.desc(), Ingestion.ingestion_id)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement).all())

    def mark_abandoned_ingestions(self) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(
            seconds=settings.INGESTION_ABANDONED_FAILED_TTL_SECONDS
        )
        abandoned = self.session.scalars(
            select(Ingestion).where(
                Ingestion.status.in_(
                    [IngestionStatus.PENDING, IngestionStatus.RECEIVING]
                ),
                Ingestion.updated_at < cutoff,
            )
        ).all()

        marked = 0
        for ingestion in abandoned:
            expected_directory = self.storage.ingestion_directory(
                identity_id=ingestion.identity_id,
                user_id=ingestion.user_id,
                ingestion_id=ingestion.ingestion_id,
            )
            expected_original = expected_directory / ingestion.document_name
            if expected_original.is_symlink() or expected_original.exists():
                logger.warning(
                    "Abandoned ingestion %s has an original requiring reconciliation.",
                    ingestion.ingestion_id,
                )
                continue

            updated = self.session.execute(
                update(Ingestion)
                .where(
                    Ingestion.ingestion_id == ingestion.ingestion_id,
                    Ingestion.status.in_(
                        [IngestionStatus.PENDING, IngestionStatus.RECEIVING]
                    ),
                    Ingestion.updated_at < cutoff,
                )
                .values(
                    status=IngestionStatus.FAILED,
                    error_code="abandoned_transfer",
                    error_message=(
                        "La réception incomplète a expiré. "
                        "Le transfert peut être relancé."
                    ),
                )
                .execution_options(synchronize_session="fetch")
            ).rowcount
            if updated == 1:
                marked += 1
            else:
                self.session.expire(ingestion)

        if marked:
            self.session.commit()

        return marked

    def get_source_path(
        self,
        *,
        ingestion: Ingestion,
    ) -> Path:
        if (
            ingestion.status != IngestionStatus.RECEIVED
            or ingestion.storage_path is None
        ):
            raise IngestionConflictError

        path = self.storage.resolve_relative_path(ingestion.storage_path)
        expected_directory = self.storage.ingestion_directory(
            identity_id=ingestion.identity_id,
            user_id=ingestion.user_id,
            ingestion_id=ingestion.ingestion_id,
        ).resolve()
        if path.parent != expected_directory or not path.is_file():
            raise IngestionNotFoundError

        return path

    def prepare_nettoyage(
        self,
        *,
        ingestion_id: UUID,
        authenticated_user: AuthenticatedUser,
    ) -> PreparationResult:
        """Extract and prepare the stored original for its authenticated owner."""

        ingestion = self.get_owned_ingestion(
            ingestion_id=ingestion_id,
            authenticated_user=authenticated_user,
        )
        source_path = self.get_source_path(ingestion=ingestion)
        # L'identité documentaire est attribuée à l'ingestion ; elle est
        # transmise à l'extraction puis conservée par la préparation.
        document = ExtractionManager().extract(
            source_path,
            document_id=str(ingestion.ingestion_id),
        )
        return PreparationManager().prepare(
            document,
            document.source_format or "",
        )

    def _delete_attempt(
        self, *, ingestion_id: UUID
    ) -> bool:
        deleted = self.session.execute(
            delete(Ingestion)
            .where(
                Ingestion.ingestion_id == ingestion_id,
                Ingestion.status.in_(
                    [IngestionStatus.PENDING, IngestionStatus.RECEIVING]
                ),
            )
            .execution_options(synchronize_session="fetch")
        ).rowcount

        if deleted != 1:
            logger.debug(
                "No attempt deleted for ingestion %s: no eligible row.",
                ingestion_id,
            )
            self.session.expire_all()
            return False

        self.session.commit()
        logger.info(
            "Deleted rejected ingestion %s (status was PENDING or RECEIVING).",
            ingestion_id,
        )
        return True

    def _mark_attempt_failed(
        self,
        *,
        ingestion_id: UUID,
        code: str,
        message: str,
    ) -> bool:
        updated = self.session.execute(
            update(Ingestion)
            .where(
                Ingestion.ingestion_id == ingestion_id,
                Ingestion.status.in_(
                    [IngestionStatus.PENDING, IngestionStatus.RECEIVING]
                ),
            )
            .values(
                status=IngestionStatus.FAILED,
                error_code=code,
                error_message=message,
            )
            .execution_options(synchronize_session="fetch")
        ).rowcount

        if updated != 1:
            logger.debug(
                "Attempt failed ignored for ingestion %s: no row updated.",
                ingestion_id,
            )
            self.session.expire_all()
            return False

        self.session.commit()
        return True

    def _reject_duplicate(
        self,
        *,
        ingestion_id: UUID,
        staged: StagedOriginal,
        stored: StoredOriginal | None = None,
    ) -> None:
        """Rejette la tentative courante sans toucher à l'ingestion acceptée."""

        self.session.rollback()
        self.storage.cleanup_staged_file(staged)

        if self._delete_attempt(ingestion_id=ingestion_id) and stored is not None:
            # Commit en erreur : ce fichier appartient à la tentative
            # perdante, et la tentative a bien été supprimée.
            try:
                stored.absolute_path.unlink(missing_ok=True)
            except OSError:
                logger.exception(
                    "Could not remove rejected duplicate file %s.",
                    stored.absolute_path,
                )

    def _resolve_attempt_state(
        self,
        *,
        ingestion_id: UUID,
        checksum_sha256: str,
        stored: StoredOriginal,
    ) -> AttemptState:
        """Distingue un état confirmé, un échec confirmé et un état incertain."""

        try:
            self.session.expire_all()
            attempt = self.session.get(Ingestion, ingestion_id)
        except Exception:
            logger.exception(
                "Indeterminate commit state for ingestion %s; "
                "definitive file %s kept for reconciliation.",
                ingestion_id,
                stored.relative_path,
            )
            return AttemptState.INDETERMINATE

        if attempt is None:
            logger.error(
                "Ingestion %s was not persisted; definitive file %s left "
                "for reconciliation.",
                ingestion_id,
                stored.relative_path,
            )
            return AttemptState.NOT_RECEIVED

        if attempt.status == IngestionStatus.RECEIVED:
            if attempt.checksum_sha256 == checksum_sha256:
                return AttemptState.RECEIVED

            logger.error(
                "Ingestion %s is RECEIVED with an unexpected checksum; "
                "definitive file %s kept for reconciliation.",
                ingestion_id,
                stored.relative_path,
            )
            return AttemptState.INDETERMINATE

        return AttemptState.NOT_RECEIVED

    def _mark_failed(
        self,
        ingestion: Ingestion,
        *,
        code: str,
        message: str,
    ) -> bool:
        updated = self.session.execute(
            update(Ingestion)
            .where(
                Ingestion.ingestion_id == ingestion.ingestion_id,
                Ingestion.status.in_(
                    [IngestionStatus.PENDING, IngestionStatus.RECEIVING]
                ),
            )
            .values(
                status=IngestionStatus.FAILED,
                error_code=code,
                error_message=message,
            )
            .execution_options(synchronize_session="fetch")
        ).rowcount

        if updated != 1:
            logger.debug(
                "Failure ignored for ingestion %s: no eligible row updated.",
                ingestion.ingestion_id,
            )
            self.session.expire(ingestion)
            return False

        self.session.commit()
        return True

    def _mark_received(
        self,
        ingestion: Ingestion,
        stored: StoredOriginal,
    ) -> bool:
        updated = self.session.execute(
            update(Ingestion)
            .where(
                Ingestion.ingestion_id == ingestion.ingestion_id,
                Ingestion.status == IngestionStatus.RECEIVING,
            )
            .values(
                status=IngestionStatus.RECEIVED,
                content_type=stored.content_type,
                size_bytes=stored.size_bytes,
                checksum_sha256=stored.checksum_sha256,
                storage_path=stored.relative_path,
                received_at=datetime.now(timezone.utc),
                error_code=None,
                error_message=None,
            )
            .execution_options(synchronize_session="fetch")
        ).rowcount

        if updated != 1:
            logger.warning(
                "Receipt not accepted for ingestion %s: no RECEIVING row updated.",
                ingestion.ingestion_id,
            )
            self.session.expire(ingestion)
            return False
        return True

    @staticmethod
    def _validate_source_identifier(
        *,
        source_type: str,
        source_identifier: str | None,
    ) -> None:
        if source_identifier is None:
            if source_type == "WEB":
                raise ValueError("Une URL HTTPS est requise pour une source WEB.")
            return

        if (
            len(source_identifier.encode("utf-8")) > 1024
            or any(
                ord(character) < 32 or ord(character) == 127
                for character in source_identifier
            )
        ):
            raise ValueError("L'identifiant de source est invalide.")

        if source_type == "WEB":
            parsed = urlsplit(source_identifier)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise ValueError("L'URL de source doit utiliser HTTPS.")
            return

        if source_type in {"LOCAL_FILE", "LOCAL_FOLDER"}:
            if (
                not source_identifier
                or "\\" in source_identifier
                or source_identifier.startswith("/")
                or any(
                    part in {"", ".", ".."}
                    for part in source_identifier.split("/")
                )
            ):
                raise ValueError("Le chemin local relatif est invalide.")
            return

        if source_identifier.startswith(("/", "\\")):
            raise ValueError("Un chemin local absolu est interdit.")

