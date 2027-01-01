"""In-memory, per-user conversation state."""
import threading


_LOCK = threading.RLock()
_HISTORIES = {}
_CONTEXTS = {}


def add_message(username: str, role: str, text: str) -> None:
    with _LOCK:
        history = _HISTORIES.setdefault(username, [])
        history.append({"role": role, "text": text})
        del history[:-100]


def get_history(username: str) -> list[dict]:
    with _LOCK:
        return [dict(item) for item in _HISTORIES.get(username, [])]


def clear_history(username: str) -> None:
    with _LOCK:
        _HISTORIES.pop(username, None)
        _CONTEXTS.pop(username, None)


def set_context(username: str, key: str, value) -> None:
    with _LOCK:
        _CONTEXTS.setdefault(username, {})[key] = value


def get_context(username: str) -> dict:
    with _LOCK:
        return dict(_CONTEXTS.get(username, {}))
