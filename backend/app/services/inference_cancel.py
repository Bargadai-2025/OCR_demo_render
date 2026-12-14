"""Stop an in-flight verification and the model HTTP call it is waiting on."""

import contextvars
import logging
import threading

logger = logging.getLogger(__name__)

_current: contextvars.ContextVar["VerificationCancel | None"] = contextvars.ContextVar(
    "verification_cancel",
    default=None,
)


class VerificationStopped(Exception):
    """The client stopped verification before the model finished."""


class VerificationCancel:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._clients = []
        self._lock = threading.Lock()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client.close()
            except Exception:
                logger.debug("closing model request failed", exc_info=True)

    def attach(self, client) -> None:
        with self._lock:
            self._clients.append(client)
        if self.cancelled:
            client.close()


def bind_cancel(cancel: VerificationCancel):
    return _current.set(cancel)


def reset_cancel(token) -> None:
    _current.reset(token)


def current_cancel() -> VerificationCancel | None:
    return _current.get()


def raise_if_stopped() -> None:
    cancel = current_cancel()
    if cancel is not None and cancel.cancelled:
        raise VerificationStopped("Verification stopped.")
