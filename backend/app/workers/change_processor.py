"""Change processor – reads change_events and queues Celery tasks.

Implemented in M-2.  This stub runs as a process and loops; in M-2 it will
poll change_events and dispatch work.
"""

from __future__ import annotations

import signal
import time

import structlog

from app.config import get_settings
from app.core.logging import configure_logging

logger = structlog.get_logger(__name__)


def run() -> None:
    """Main loop for the change processor."""
    settings = get_settings()
    configure_logging(settings.APP_ENV)

    logger.info("change_processor starting")

    stop = False

    def _handle_signal(sig: int, frame: object) -> None:
        nonlocal stop
        logger.info("change_processor stopping", signal=sig)
        stop = True

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    while not stop:
        # M-2: poll change_events, dispatch Celery tasks
        time.sleep(1)

    logger.info("change_processor stopped")


if __name__ == "__main__":
    run()
