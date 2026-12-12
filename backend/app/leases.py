"""Worker leases in `monitor_state`: one process runs a job per interval, failures back off exponentially."""
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.models import MonitorState

LEASE_SECONDS = 3600


def claim(key, interval, start, session=get_session):
    """Take the lease for `key` when it is due; return the lease value, or None when not due or taken."""
    with session() as db, db.begin():
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(MonitorState).values(key=key).on_conflict_do_nothing())
        eligible = (MonitorState.key == key, MonitorState.lease <= start, MonitorState.retry_at <= start,
                    (MonitorState.last_run == 0) | (MonitorState.last_run + interval <= start))
        lease = start + LEASE_SECONDS
        if not db.execute(update(MonitorState).where(*eligible).values(lease=lease)).rowcount:
            return None
    return lease


def release(key, lease, success, end, session=get_session):
    with session() as db, db.begin():
        state = db.get(MonitorState, key)
        failures = 0 if success else state.failures + 1
        db.execute(update(MonitorState).where(MonitorState.key == key, MonitorState.lease == lease)
                   .values(lease=0, failures=failures, last_run=end if success else state.last_run,
                           retry_at=0 if success else end + min(3600, 30 * 2 ** min(7, failures))))


def request_run(key, now, session=get_session):
    """Make `key` due on the worker's next pass (the interval is skipped, a running job or a back-off is not).

    Returns False when the job is running or backing off after a failure, so nothing was requested."""
    with session() as db, db.begin():
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(MonitorState).values(key=key).on_conflict_do_nothing())
        return bool(db.execute(update(MonitorState).where(MonitorState.key == key, MonitorState.lease <= now,
                                                          MonitorState.retry_at <= now)
                               .values(last_run=0)).rowcount)
