"""gunicorn config (DESIGN.md §10.1, ADR-0002, ADR-0007).

    gunicorn -c gunicorn.conf.py --workers 1 --worker-class gthread --threads 16 \
             --bind 0.0.0.0:$PORT "redline.api.app:create_app()"

The poller and worker threads start in `post_worker_init`: that hook runs in the worker
process, after fork and after the app is loaded, so nothing starts at import time and
`--preload` (which would start them in the master) is refused. On SIGTERM/SIGINT/SIGQUIT
the threads are stopped first, then gunicorn's own handler runs its graceful shutdown.
Set REDLINE_JOBS=0 to serve the API without the background loops (local dev with a
separate `python -m redline.jobs.worker`).
"""

from __future__ import annotations

import logging
import os
import signal

workers = 1
worker_class = "gthread"
threads = 16
timeout = 120  # SSE streams are long-lived; gthread only times out a stuck handler
graceful_timeout = 20
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = "info"

_runner = None


def on_starting(server):  # noqa: ANN001
    if server.cfg.preload_app:
        # Render's default GUNICORN_CMD_ARGS is "--preload --access-logfile - --bind=…";
        # the service sets GUNICORN_CMD_ARGS="--access-logfile -" to drop the preload.
        raise SystemExit(
            "gunicorn --preload is not supported: the broker and job threads must start after "
            f"fork (GUNICORN_CMD_ARGS={os.environ.get('GUNICORN_CMD_ARGS')!r})"
        )


def post_worker_init(worker):  # noqa: ANN001
    global _runner
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if os.environ.get("REDLINE_JOBS", "1") != "1":
        worker.log.info("REDLINE_JOBS=0: no poller/worker threads in this process")
        return

    from redline.jobs.runner import JobRunner

    _runner = JobRunner()
    _runner.start()

    def chain(signum):  # noqa: ANN001
        previous = signal.getsignal(signum)

        def handler(s, frame):  # noqa: ANN001
            if _runner is not None:
                _runner.stop()
            if callable(previous):
                previous(s, frame)

        signal.signal(signum, handler)

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGQUIT):
        chain(signum)


def worker_exit(server, worker):  # noqa: ANN001
    if _runner is not None:
        _runner.stop()
