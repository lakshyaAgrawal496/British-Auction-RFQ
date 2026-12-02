from datetime import datetime, timezone


def utcnow() -> datetime:
    """Current time as a naive UTC datetime.

    All datetimes are stored and compared as naive UTC. Conversion from/to
    timezone-aware values happens only at the API boundary (see schemas).
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
