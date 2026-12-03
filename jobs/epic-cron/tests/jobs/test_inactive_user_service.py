"""Tests for proponent inactivity deactivation (DEACTIVATE_INACTIVE_USERS)."""

import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from flask import Flask
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = PROJECT_ROOT / 'src'
for _path in (PROJECT_ROOT, SRC_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from epic_cron.models.external.submit import (  # noqa: E402
    USER_STATUS_ACTIVE, USER_STATUS_INACTIVE, SubmitAccountUser, SubmitUser)
from epic_cron.services.inactive_user_service import InactiveUserService, _subtract_months  # noqa: E402


class FakeUser:
    """Minimal stand-in for a SubmitUser row."""

    def __init__(self, user_id, status_id=USER_STATUS_ACTIVE):
        """Create a user with the given status."""
        self.id = user_id
        self.status_id = status_id


def _service_with_stale_users(stale_users):
    """Run the service with a mocked session yielding the given stale users.

    Returns a tuple of (updated_count, session_mock).
    """
    app = Flask(__name__)
    with app.app_context(), patch(
        'epic_cron.services.inactive_user_service.session_scope'
    ) as session_scope:
        session = session_scope.return_value.__enter__.return_value
        query = session.query.return_value.join.return_value.filter.return_value
        query.with_for_update.return_value.all.return_value = stale_users

        count = InactiveUserService.deactivate_inactive_proponents(
            session_factory=object(),
            reference_time=datetime(2026, 9, 28),
        )
        return count, session


def test_deactivates_stale_active_proponents():
    """Users returned by the stale query are flipped to INACTIVE and counted."""
    users = [FakeUser(1), FakeUser(2)]

    count, session = _service_with_stale_users(users)

    assert count == 2
    assert all(u.status_id == USER_STATUS_INACTIVE for u in users)
    session.commit.assert_called_once()


def test_no_stale_users_returns_zero():
    """When nothing matches the filter, nothing is updated and count is 0."""
    count, session = _service_with_stale_users([])

    assert count == 0
    session.commit.assert_called_once()


def test_cutoff_is_six_months_before_reference():
    """The inactivity cutoff is exactly six calendar months before now."""
    reference = datetime(2026, 9, 28, 3, 30)

    cutoff = _subtract_months(reference, 6)

    assert cutoff == datetime(2026, 3, 28, 3, 30)


def test_cutoff_clamps_day_for_shorter_month():
    """Subtracting months clamps the day to the last valid day of the month."""
    # August 31 minus 6 months lands in February, which has no 31st.
    reference = datetime(2026, 8, 31)

    cutoff = _subtract_months(reference, 6)

    assert cutoff == datetime(2026, 2, 28)


def test_cutoff_crosses_year_boundary():
    """Subtracting months rolls the year back when needed."""
    reference = datetime(2026, 2, 15)

    cutoff = _subtract_months(reference, 6)

    assert cutoff == datetime(2025, 8, 15)


def test_cutoff_uses_last_login_or_tracking_start_and_preserves_revocation():
    """Exercise the actual eligibility query, including users with unknown history."""
    engine = create_engine('sqlite://')
    SubmitUser.__table__.create(engine)
    SubmitAccountUser.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    old, recent = datetime(2026, 3, 28), datetime(2026, 9, 1)
    with sessions.begin() as session:
        for i, (login, baseline, status, kind) in enumerate([
            (None, old, 1, 'PROPONENT'), (None, recent, 1, 'PROPONENT'),
            (recent, old, 1, 'PROPONENT'), (old, recent, 1, 'PROPONENT'),
            (old, old, 3, 'PROPONENT'), (old, old, 1, 'STAFF'),
        ], start=1):
            session.add(SubmitUser(id=i, auth_guid=str(i), type=kind, status_id=status))
            session.add(SubmitAccountUser(id=i, user_id=i, last_login_at=login,
                                          inactivity_tracking_started_at=baseline))
    with Flask(__name__).app_context():
        assert InactiveUserService.deactivate_inactive_proponents(sessions, datetime(2026, 9, 28)) == 2
    with sessions() as session:
        assert [u.status_id for u in session.query(SubmitUser).order_by(SubmitUser.id)] == [2, 1, 1, 2, 3, 1]


def test_cron_skips_login_in_progress():
    """A login holding the user lock wins while cron still processes other stale users."""
    url = os.getenv('TEST_POSTGRES_URL')
    if not url:
        pytest.skip('Set TEST_POSTGRES_URL to exercise PostgreSQL row locking')

    engine = create_engine(url, connect_args={'options': '-c lock_timeout=3000'})
    schema = f'inactivity_{uuid4().hex}'
    isolated = engine.execution_options(schema_translate_map={None: schema})
    sessions = sessionmaker(bind=isolated)
    old, now = datetime(2025, 1, 1), datetime(2026, 9, 28)
    try:
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
        with isolated.begin() as conn:
            SubmitUser.__table__.create(conn)
            SubmitAccountUser.__table__.create(conn)
        with sessions.begin() as session:
            for user_id in (1, 2):
                session.add(SubmitUser(id=user_id, auth_guid=str(user_id),
                                       type='PROPONENT', status_id=USER_STATUS_ACTIVE))
                session.add(SubmitAccountUser(id=user_id, user_id=user_id, inactivity_tracking_started_at=old))

        with Flask(__name__).app_context():
            with sessions.begin() as login:
                # Submit takes this user lock before it writes the fresh login timestamp.
                login.query(SubmitUser).filter_by(id=1).with_for_update().one()
                assert InactiveUserService.deactivate_inactive_proponents(sessions, now) == 1
                login.get(SubmitAccountUser, 1).last_login_at = now
            assert InactiveUserService.deactivate_inactive_proponents(sessions, now) == 0
        with sessions() as session:
            assert session.get(SubmitUser, 1).status_id == USER_STATUS_ACTIVE
            assert session.get(SubmitUser, 2).status_id == USER_STATUS_INACTIVE
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS {schema} CASCADE'))
        engine.dispose()
