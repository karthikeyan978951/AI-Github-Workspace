"""Short-lived, user-scoped GitHub Device Flow tokens held only in process memory."""
import os
import secrets
import threading
import time

import requests
from dotenv import load_dotenv

load_dotenv()

DEVICE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API_USER_URL = "https://api.github.com/user"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_FLOWS = {}
_FLOW_LOCKS = {}
_LOCK = threading.RLock()


class GitHubOAuthError(Exception):
    """A safe, user-facing GitHub authorization error."""


def _client_id() -> str:
    value = os.environ.get("GITHUB_CLIENT_ID", "").strip()
    if not value:
        raise GitHubOAuthError(
            "Private repository access is not configured. Set GITHUB_CLIENT_ID and enable "
            "Device Flow for your GitHub OAuth App."
        )
    return value


def _prune_flows() -> None:
    now = time.time()
    expired = [
        flow_id for flow_id, flow in _FLOWS.items()
        if flow["expires_at"] <= now
    ]
    for flow_id in expired:
        del _FLOWS[flow_id]
        _FLOW_LOCKS.pop(flow_id, None)
    while len(_FLOWS) > 100:
        del _FLOWS[next(iter(_FLOWS))]


def start_device_flow(username: str) -> dict:
    client_id = _client_id()
    form = {"client_id": client_id}
    scope = os.environ.get("GITHUB_OAUTH_SCOPE", "").strip()
    if scope:
        form["scope"] = scope
    try:
        response = requests.post(
            DEVICE_URL,
            data=form,
            headers={"Accept": "application/json"},
            timeout=(5, 20),
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as error:
        raise GitHubOAuthError("Could not start GitHub authorization. Try again later.") from error
    required = {"device_code", "user_code", "verification_uri", "expires_in", "interval"}
    if not required.issubset(data):
        raise GitHubOAuthError("GitHub returned an incomplete device authorization response.")
    if data["verification_uri"] != "https://github.com/login/device":
        raise GitHubOAuthError("GitHub returned an unexpected authorization URL.")

    flow_id = secrets.token_urlsafe(32)
    now = time.time()
    flow = {
        "username": username,
        "device_code": data["device_code"],
        "user_code": data["user_code"],
        "verification_uri": data["verification_uri"],
        "interval": max(int(data["interval"]), 5),
        "next_poll_at": now + max(int(data["interval"]), 5),
        "expires_at": now + int(data["expires_in"]),
        "access_token": None,
        "refresh_token": None,
        "token_expires_at": None,
        "github_username": None,
    }
    with _LOCK:
        _prune_flows()
        _FLOWS[flow_id] = flow
        _FLOW_LOCKS[flow_id] = threading.Lock()
    return {
        "flow_id": flow_id,
        "user_code": flow["user_code"],
        "verification_uri": flow["verification_uri"],
        "expires_in": int(data["expires_in"]),
        "poll_interval": flow["interval"],
    }


def _token_response(form: dict) -> dict:
    try:
        response = requests.post(
            TOKEN_URL,
            data=form,
            headers={"Accept": "application/json"},
            timeout=(5, 20),
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise GitHubOAuthError("GitHub authorization could not be completed. Try again.") from error


def poll_device_flow(flow_id: str, username: str) -> dict:
    client_id = _client_id()
    with _LOCK:
        _prune_flows()
        flow = _FLOWS.get(flow_id)
        if not flow or flow["username"] != username:
            raise GitHubOAuthError("Authorization session expired. Start GitHub authorization again.")
        if flow.get("access_token"):
            return {"status": "authorized", "github_username": flow["github_username"]}
        wait_seconds = flow["next_poll_at"] - time.time()
        if wait_seconds > 0:
            return {"status": "pending", "retry_after": max(1, int(wait_seconds + 0.99))}
        device_code = flow["device_code"]
        interval = flow["interval"]

    result = _token_response(
        {
            "client_id": client_id,
            "device_code": device_code,
            "grant_type": DEVICE_GRANT,
        }
    )
    error = result.get("error")
    if error == "authorization_pending":
        with _LOCK:
            if flow_id in _FLOWS:
                _FLOWS[flow_id]["next_poll_at"] = time.time() + interval
        return {"status": "pending", "retry_after": interval}
    if error == "slow_down":
        with _LOCK:
            if flow_id in _FLOWS:
                _FLOWS[flow_id]["interval"] = interval + 5
                _FLOWS[flow_id]["next_poll_at"] = time.time() + interval + 5
        return {"status": "pending", "retry_after": interval + 5}
    if error == "expired_token":
        with _LOCK:
            _FLOWS.pop(flow_id, None)
        raise GitHubOAuthError("GitHub authorization code expired. Start again.")
    if error in {"access_denied", "incorrect_client_credentials"}:
        with _LOCK:
            _FLOWS.pop(flow_id, None)
        raise GitHubOAuthError("GitHub authorization was denied or could not be verified.")
    access_token = result.get("access_token")
    if not access_token:
        raise GitHubOAuthError("GitHub did not provide an access token.")

    try:
        user_response = requests.get(
            API_USER_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {access_token}",
                "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "PrivateDocs-GitHub-Analyzer/1.0",
            },
            timeout=(5, 20),
        )
        user_response.raise_for_status()
        github_username = user_response.json().get("login")
    except (requests.RequestException, ValueError) as error:
        with _LOCK:
            _FLOWS.pop(flow_id, None)
        raise GitHubOAuthError("Could not verify the authorized GitHub account.") from error
    if not github_username:
        with _LOCK:
            _FLOWS.pop(flow_id, None)
        raise GitHubOAuthError("GitHub did not identify the authorized account.")

    expires_in = int(result.get("expires_in", 8 * 60 * 60))
    with _LOCK:
        flow = _FLOWS.get(flow_id)
        if not flow or flow["username"] != username:
            raise GitHubOAuthError("Authorization session expired. Start again.")
        flow["device_code"] = ""
        flow["access_token"] = access_token
        flow["refresh_token"] = result.get("refresh_token")
        flow["token_expires_at"] = time.time() + expires_in
        flow["github_username"] = github_username
        refresh_lifetime = int(result.get("refresh_token_expires_in", 0))
        flow["expires_at"] = time.time() + (
            refresh_lifetime if flow["refresh_token"] and refresh_lifetime else expires_in
        )
    return {"status": "authorized", "github_username": github_username}


def _refresh_flow_token(flow_id: str, username: str) -> str:
    with _LOCK:
        flow = _FLOWS.get(flow_id)
        if not flow or flow["username"] != username:
            raise GitHubOAuthError("GitHub authorization session expired. Reconnect your account.")
        if flow["token_expires_at"] - time.time() >= 60:
            return flow["access_token"]
        refresh_token = flow.get("refresh_token")
        if not refresh_token:
            flow["access_token"] = None
            raise GitHubOAuthError("GitHub authorization expired. Reconnect your account.")
    result = _token_response(
        {
            "client_id": _client_id(),
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
    )
    if result.get("error") or not result.get("access_token"):
        with _LOCK:
            flow = _FLOWS.get(flow_id)
            if flow and flow["username"] == username:
                flow["access_token"] = None
                flow["refresh_token"] = None
        raise GitHubOAuthError("GitHub authorization expired. Reconnect your account.")
    with _LOCK:
        flow = _FLOWS.get(flow_id)
        if not flow or flow["username"] != username:
            raise GitHubOAuthError("GitHub authorization session expired. Reconnect your account.")
        flow["access_token"] = result["access_token"]
        flow["refresh_token"] = result.get("refresh_token", refresh_token)
        flow["token_expires_at"] = time.time() + int(result.get("expires_in", 8 * 60 * 60))
        refresh_lifetime = int(result.get("refresh_token_expires_in", 0))
        if refresh_lifetime:
            flow["expires_at"] = time.time() + refresh_lifetime
        return flow["access_token"]


def get_authorization_token(flow_id: str | None, username: str) -> str | None:
    if not flow_id:
        return None
    with _LOCK:
        _prune_flows()
        flow = _FLOWS.get(flow_id)
        if not flow or flow["username"] != username or not flow.get("access_token"):
            raise GitHubOAuthError("Authorize GitHub first, or reconnect the expired session.")
        flow_lock = _FLOW_LOCKS.setdefault(flow_id, threading.Lock())
    with flow_lock:
        with _LOCK:
            flow = _FLOWS.get(flow_id)
            if not flow or flow["username"] != username or not flow.get("access_token"):
                raise GitHubOAuthError("Authorize GitHub first, or reconnect the expired session.")
            if flow["token_expires_at"] - time.time() >= 60:
                return flow["access_token"]
        return _refresh_flow_token(flow_id, username)


def disconnect(flow_id: str | None, username: str) -> None:
    if not flow_id:
        return
    with _LOCK:
        flow = _FLOWS.get(flow_id)
        if flow and flow["username"] == username:
            del _FLOWS[flow_id]
            _FLOW_LOCKS.pop(flow_id, None)
