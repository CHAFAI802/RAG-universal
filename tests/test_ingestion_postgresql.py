import asyncio
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.base import Base
from app.core.config import settings
from app.core.database import engine
from app.core.dependencies import get_db
from app.main import app
from app.modules.credentials.models import Credential, CredentialOwnerType
from app.modules.credentials.services import CredentialService
from app.modules.identity.models import Identity, IdentityType
from app.modules.ingestion.dependencies import get_authenticated_user
from app.modules.ingestion.models import Ingestion, IngestionStatus
from app.modules.ingestion.services import (
    IngestionReceiveError,
    IngestionService,
)
from app.modules.ingestion.storage import StagedOriginal, StoredOriginal
from app.modules.users.models import User


@pytest.fixture(scope="module")
def postgres_test_engine():
    if engine.url.database != "rag_universal_test":
        pytest.skip("PostgreSQL ingestion integration requires rag_universal_test.")

    Base.metadata.create_all(bind=engine)
    yield engine


def _create_account(postgres_test_engine, *, suffix: str):
    username = f"ingest-pg-{suffix}"
    password = "PostgreSQLIngestionPassword-2026!"

    with Session(postgres_test_engine) as db:
        identity = Identity(
            identity_type=IdentityType.HUMAN,
            display_name=f"PostgreSQL ingestion {suffix}",
        )
        db.add(identity)
        db.flush()
        user = User(identity_id=identity.identity_id)
        db.add(user)
        db.flush()
        credential = CredentialService(db).create_username_password_credential(
            identity_id=identity.identity_id,
            username=username,
            password=password,
            owner_type=CredentialOwnerType.USER,
            user_id=user.user_id,
        )
        db.commit()
        return (
            identity.identity_id,
            user.user_id,
            credential.credential_id,
            username,
            password,
        )


def _delete_account(postgres_test_engine, identity_id, user_id, credential_id):
    with Session(postgres_test_engine) as db:
        db.execute(
            delete(Ingestion).where(
                Ingestion.identity_id == identity_id,
                Ingestion.user_id == user_id,
            )
        )
        db.execute(
            delete(Credential).where(Credential.credential_id == credential_id)
        )
        db.execute(delete(User).where(User.user_id == user_id))
        db.execute(delete(Identity).where(Identity.identity_id == identity_id))
        db.commit()


def test_postgresql_enforces_unique_owner_checksum(postgres_test_engine):
    identity_id, user_id, credential_id, _, _ = _create_account(
        postgres_test_engine,
        suffix=uuid.uuid4().hex[:8],
    )

    constraint_names = {
        constraint["name"]
        for constraint in inspect(postgres_test_engine).get_unique_constraints(
            "ingestions"
        )
    }
    assert "uq_ingestions_owner_checksum" in constraint_names

    checksum = "a" * 64
    try:
        with Session(postgres_test_engine) as db:
            first = Ingestion(
                identity_id=identity_id,
                user_id=user_id,
                source_type="UPLOAD",
                document_name="first.txt",
            )
            first.checksum_sha256 = checksum
            db.add(first)
            db.flush()
            db.commit()

        with Session(postgres_test_engine) as db:
            duplicate = Ingestion(
                identity_id=identity_id,
                user_id=user_id,
                source_type="UPLOAD",
                document_name="duplicate.txt",
            )
            duplicate.checksum_sha256 = checksum
            db.add(duplicate)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

        # PostgreSQL autorise plusieurs NULL : les tentatives PENDING
        # sans checksum restent valides.
        with Session(postgres_test_engine) as db:
            db.add(
                Ingestion(
                    identity_id=identity_id,
                    user_id=user_id,
                    source_type="UPLOAD",
                    document_name="pending-one.txt",
                )
            )
            db.add(
                Ingestion(
                    identity_id=identity_id,
                    user_id=user_id,
                    source_type="UPLOAD",
                    document_name="pending-two.txt",
                )
            )
            db.commit()
    finally:
        _delete_account(
            postgres_test_engine,
            identity_id,
            user_id,
            credential_id,
        )


def test_postgresql_concurrent_same_checksum_accepts_only_one(
    postgres_test_engine,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(settings, "AUTH_TOKEN_SECRET", "test-only-secret-" + "x" * 32)
    monkeypatch.setattr(settings, "AUTH_TOKEN_TTL_SECONDS", 900)
    monkeypatch.setattr(
        settings,
        "INGESTION_TEMP_STORAGE_PATH",
        str(tmp_path / "concurrent-temporary"),
    )
    monkeypatch.setattr(settings, "INGESTION_MAX_FILE_SIZE_BYTES", 1024)
    monkeypatch.setattr(settings, "INGESTION_ALLOWED_EXTENSIONS", "txt")

    identity_id, user_id, credential_id, username, password = _create_account(
        postgres_test_engine,
        suffix=uuid.uuid4().hex[:12],
    )

    def override_get_db():
        with Session(postgres_test_engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            ingestion_ids = []
            for name in ("concurrent-one.txt", "concurrent-two.txt"):
                created = client.post(
                    "/api/v1/ingestions",
                    json={"document_name": name},
                    headers=headers,
                )
                assert created.status_code == 201
                ingestion_ids.append(uuid.UUID(created.json()["ingestion_id"]))

            barrier = threading.Barrier(2)

            def attempt(ingestion_id):
                async def chunks():
                    yield b"same concurrent content"

                with Session(postgres_test_engine) as db:
                    authenticated_user = get_authenticated_user(
                        HTTPAuthorizationCredentials(
                            scheme="Bearer",
                            credentials=token,
                        ),
                        db,
                    )
                    service = IngestionService(db)
                    barrier.wait(timeout=10)
                    try:
                        asyncio.run(
                            service.receive_stream(
                                ingestion_id=ingestion_id,
                                authenticated_user=authenticated_user,
                                chunks=chunks(),
                            )
                        )
                    except IngestionReceiveError as exc:
                        return exc.code
                    return "accepted"

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(attempt, ingestion_ids))

            assert sorted(results) == ["accepted", "duplicate_document"]

            with Session(postgres_test_engine) as db:
                rows = db.scalars(
                    select(Ingestion).where(
                        Ingestion.identity_id == identity_id,
                        Ingestion.user_id == user_id,
                    )
                ).all()
                assert len(rows) == 1
                assert rows[0].status == IngestionStatus.RECEIVED
    finally:
        app.dependency_overrides.clear()
        _delete_account(
            postgres_test_engine,
            identity_id,
            user_id,
            credential_id,
        )


@pytest.mark.parametrize(
    "operation",
    ["mark_failed", "mark_attempt_failed", "delete_attempt", "reject_duplicate"],
)
def test_postgresql_accepted_ingestion_survives_concurrent_rejection(
    postgres_test_engine,
    monkeypatch,
    tmp_path,
    operation,
):
    monkeypatch.setattr(
        settings,
        "INGESTION_TEMP_STORAGE_PATH",
        str(tmp_path / "concurrent-accepted"),
    )
    identity_id, user_id, credential_id, _, _ = _create_account(
        postgres_test_engine,
        suffix=uuid.uuid4().hex[:12],
    )
    ingestion_id = uuid.uuid4()
    relative_path = f"{identity_id}/{user_id}/{ingestion_id}/accepted.txt"
    accepted_file = tmp_path / "concurrent-accepted" / relative_path
    accepted_file.parent.mkdir(parents=True)
    accepted_file.write_bytes(b"accepted original")

    try:
        with Session(postgres_test_engine) as db:
            db.add(
                Ingestion(
                    ingestion_id=ingestion_id,
                    identity_id=identity_id,
                    user_id=user_id,
                    source_type="UPLOAD",
                    document_name="accepted.txt",
                    status=IngestionStatus.RECEIVING,
                )
            )
            db.commit()

        with Session(postgres_test_engine) as accepting:
            accepting.execute(
                update(Ingestion)
                .where(Ingestion.ingestion_id == ingestion_id)
                .values(
                    status=IngestionStatus.RECEIVED,
                    content_type="text/plain",
                    size_bytes=len(b"accepted original"),
                    checksum_sha256=uuid.uuid4().hex * 2,
                    storage_path=relative_path,
                    received_at=datetime.now(timezone.utc),
                )
            )

            ready = threading.Event()
            backend_pid: list[int] = []

            def reject():
                with Session(postgres_test_engine) as db:
                    service = IngestionService(db)
                    if operation == "mark_failed":
                        attempt = db.get(Ingestion, ingestion_id)
                        assert attempt.status == IngestionStatus.RECEIVING
                    backend_pid.append(db.scalar(text("SELECT pg_backend_pid()")))
                    ready.set()

                    if operation == "mark_failed":
                        service._mark_failed(
                            attempt,
                            code="racing_failure",
                            message="must not overwrite acceptance",
                        )
                    elif operation == "mark_attempt_failed":
                        service._mark_attempt_failed(
                            ingestion_id=ingestion_id,
                            code="racing_failure",
                            message="must not overwrite acceptance",
                        )
                    elif operation == "delete_attempt":
                        service._delete_attempt(ingestion_id=ingestion_id)
                    else:
                        staged = StagedOriginal(
                            identity_id=identity_id,
                            user_id=user_id,
                            ingestion_id=ingestion_id,
                            filename="accepted.txt",
                            staging_path=tmp_path / "missing-stage.part",
                            size_bytes=len(b"accepted original"),
                            checksum_sha256="a" * 64,
                            content_type="text/plain",
                        )
                        stored = StoredOriginal(
                            relative_path=relative_path,
                            absolute_path=accepted_file,
                            size_bytes=len(b"accepted original"),
                            checksum_sha256="a" * 64,
                            content_type="text/plain",
                        )
                        service._reject_duplicate(
                            ingestion_id=ingestion_id,
                            staged=staged,
                            stored=stored,
                        )

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(reject)
                assert ready.wait(timeout=10)

                deadline = time.monotonic() + 10
                blocked = False
                while time.monotonic() < deadline:
                    with Session(postgres_test_engine) as monitor:
                        wait_type = monitor.scalar(
                            text(
                                "SELECT wait_event_type "
                                "FROM pg_stat_activity WHERE pid = :pid"
                            ),
                            {"pid": backend_pid[0]},
                        )
                    if wait_type == "Lock":
                        blocked = True
                        break
                    time.sleep(0.01)

                assert blocked, "rejection query did not block on the acceptance lock"
                accepting.commit()
                future.result(timeout=10)

        with Session(postgres_test_engine) as db:
            row = db.get(Ingestion, ingestion_id)
            assert row.status == IngestionStatus.RECEIVED
            assert row.storage_path == relative_path
        assert accepted_file.read_bytes() == b"accepted original"
    finally:
        _delete_account(
            postgres_test_engine,
            identity_id,
            user_id,
            credential_id,
        )


@pytest.mark.parametrize("concurrent_change", ["received", "renewed"])
def test_postgresql_abandoned_cleanup_revalidates_concurrent_changes(
    postgres_test_engine,
    monkeypatch,
    concurrent_change,
):
    monkeypatch.setattr(settings, "INGESTION_ABANDONED_FAILED_TTL_SECONDS", 60)
    identity_id, user_id, credential_id, _, _ = _create_account(
        postgres_test_engine,
        suffix=uuid.uuid4().hex[:12],
    )
    with Session(postgres_test_engine) as db:
        ingestion = Ingestion(
            identity_id=identity_id,
            user_id=user_id,
            source_type="UPLOAD",
            document_name="stale.txt",
        )
        db.add(ingestion)
        db.commit()
        ingestion_id = ingestion.ingestion_id
        ingestion.updated_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()

    selected = threading.Event()
    resume = threading.Event()
    try:
        def cleanup():
            with Session(postgres_test_engine) as db:
                service = IngestionService(db)
                original_directory = service.storage.ingestion_directory

                def pause_after_selection(**kwargs):
                    selected.set()
                    if not resume.wait(timeout=10):
                        raise TimeoutError("concurrent update was not released")
                    return original_directory(**kwargs)

                service.storage.ingestion_directory = pause_after_selection
                return service.mark_abandoned_ingestions()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(cleanup)
            assert selected.wait(timeout=10)

            with Session(postgres_test_engine) as db:
                if concurrent_change == "received":
                    db.execute(
                        update(Ingestion)
                        .where(Ingestion.ingestion_id == ingestion_id)
                        .values(status=IngestionStatus.RECEIVED)
                    )
                else:
                    db.execute(
                        update(Ingestion)
                        .where(Ingestion.ingestion_id == ingestion_id)
                        .values(updated_at=datetime.now(timezone.utc))
                    )
                db.commit()

            resume.set()
            assert future.result(timeout=10) == 0

        with Session(postgres_test_engine) as db:
            row = db.get(Ingestion, ingestion_id)
            if concurrent_change == "received":
                assert row.status == IngestionStatus.RECEIVED
            else:
                assert row.status == IngestionStatus.PENDING
                assert row.updated_at >= datetime.now(timezone.utc) - timedelta(
                    seconds=60
                )
    finally:
        resume.set()
        _delete_account(
            postgres_test_engine,
            identity_id,
            user_id,
            credential_id,
        )


def test_postgresql_ingestion_persists_owner_and_original(
    postgres_test_engine,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(settings, "AUTH_TOKEN_SECRET", "test-only-secret-" + "x" * 32)
    monkeypatch.setattr(settings, "AUTH_TOKEN_TTL_SECONDS", 900)
    monkeypatch.setattr(
        settings,
        "INGESTION_TEMP_STORAGE_PATH",
        str(tmp_path / "postgres-temporary"),
    )
    monkeypatch.setattr(settings, "INGESTION_MAX_FILE_SIZE_BYTES", 1024)
    monkeypatch.setattr(settings, "INGESTION_ALLOWED_EXTENSIONS", "txt")

    owner = uuid.uuid4().hex[:12]
    username = f"ingest-pg-{owner}"
    password = "PostgreSQLIngestionPassword-2026!"

    with Session(postgres_test_engine) as db:
        identity = Identity(
            identity_type=IdentityType.HUMAN,
            display_name="PostgreSQL ingestion test",
        )
        db.add(identity)
        db.flush()
        user = User(identity_id=identity.identity_id)
        db.add(user)
        db.flush()
        credential = CredentialService(db).create_username_password_credential(
            identity_id=identity.identity_id,
            username=username,
            password=password,
            owner_type=CredentialOwnerType.USER,
            user_id=user.user_id,
        )
        db.commit()
        identity_id = identity.identity_id
        user_id = user.user_id
        credential_id = credential.credential_id

    def override_get_db():
        with Session(postgres_test_engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            created = client.post(
                "/api/v1/ingestions",
                json={"document_name": "postgres.txt"},
                headers=headers,
            )
            assert created.status_code == 201
            ingestion_id = created.json()["ingestion_id"]

            received = client.put(
                f"/api/v1/ingestions/{ingestion_id}/source",
                content=b"postgres original",
                headers=headers,
            )
            assert received.status_code == 200
            assert received.json()["status"] == "RECEIVED"
            assert received.json()["identity_id"] == str(identity_id)
            assert received.json()["user_id"] == str(user_id)

            with Session(postgres_test_engine) as db:
                row = db.get(Ingestion, uuid.UUID(ingestion_id))
                assert row is not None
                assert row.identity_id == identity_id
                assert row.user_id == user_id
                assert row.status.value == "RECEIVED"

            source = client.get(
                f"/api/v1/ingestions/{ingestion_id}/source",
                headers=headers,
            )
            assert source.status_code == 200
            assert source.content == b"postgres original"
    finally:
        app.dependency_overrides.clear()
        with Session(postgres_test_engine) as db:
            db.execute(
                delete(Ingestion).where(
                    Ingestion.identity_id == identity_id,
                    Ingestion.user_id == user_id,
                )
            )
            db.execute(
                delete(Credential).where(
                    Credential.credential_id == credential_id
                )
            )
            db.execute(delete(User).where(User.user_id == user_id))
            db.execute(
                delete(Identity).where(Identity.identity_id == identity_id)
            )
            db.commit()
