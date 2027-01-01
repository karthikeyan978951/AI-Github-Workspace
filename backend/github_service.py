"""Bounded GitHub REST API extraction for public and explicitly authorized repositories."""
import base64
import copy
import re
import threading
import time
from collections import OrderedDict
from urllib.parse import quote, urlparse

import requests

API_ROOT = "https://api.github.com"
API_VERSION = "2026-03-10"
MAX_PROFILE_REPOSITORIES = 500
MAX_ANALYSIS_FILES = 12
MAX_FILE_BYTES = 30_000
MAX_ANALYSIS_CHARACTERS = 90_000
CACHE_SECONDS = 900
_CACHE = OrderedDict()
_CACHE_LOCK = threading.RLock()
_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
_MANIFESTS = {
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "package.json",
    "package-lock.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "dockerfile",
    "docker-compose.yml",
    "compose.yml",
    "go.mod",
    "cargo.toml",
    "gemfile",
    "composer.json",
    "makefile",
    ".gitignore",
}
_SOURCE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".cs",
    ".php", ".rb", ".swift", ".kt", ".scala", ".sql",
}
_SKIP_PARTS = {
    ".git", ".github", "node_modules", "vendor", "dist", "build", "target",
    "__pycache__", ".venv", "venv", "coverage", "site-packages",
}


class GitHubAPIError(Exception):
    """A safe, user-facing GitHub API failure."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def parse_github_url(value: str, require_repository: bool = False) -> tuple[str, str | None]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Enter a GitHub profile or repository URL.")
    parsed = urlparse(value.strip())
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Use a standard https://github.com URL without a custom port.") from error
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"github.com", "www.github.com"}
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use a public https://github.com/<user> or /<user>/<repo> URL.")
    path = parsed.path.strip("/")
    parts = path.split("/") if path else []
    if (
        not 1 <= len(parts) <= 2
        or any(not _NAME_PATTERN.fullmatch(part) or part in {".", ".."} for part in parts)
        or (require_repository and len(parts) != 2)
    ):
        raise ValueError("Use a GitHub profile URL or a single repository URL.")
    return parts[0], parts[1] if len(parts) == 2 else None


def _cache_read(key: tuple):
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is None:
            return None
        expires_at, value = cached
        if expires_at <= now:
            del _CACHE[key]
            return None
        _CACHE.move_to_end(key)
        return copy.deepcopy(value)


def _cache_write(key: tuple, value) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic() + CACHE_SECONDS, copy.deepcopy(value))
        _CACHE.move_to_end(key)
        while len(_CACHE) > 64:
            _CACHE.popitem(last=False)


class GitHubClient:
    def __init__(self, token: str | None = None):
        if token and (len(token) > 500 or any(char.isspace() for char in token)):
            raise ValueError("The GitHub authorization token is invalid.")
        self.token = token
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "PrivateDocs-GitHub-Analyzer/1.0",
            }
        )
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def request(self, url: str, params: dict | None = None) -> requests.Response:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise GitHubAPIError("GitHub API returned an unexpected endpoint.")
        try:
            response = self.session.get(
                url, params=params, timeout=(5, 25), allow_redirects=False
            )
        except requests.Timeout as error:
            raise GitHubAPIError("GitHub did not respond before the request timed out.", 504) from error
        except requests.ConnectionError as error:
            raise GitHubAPIError("Cannot connect to the GitHub API.", 502) from error

        if response.status_code in {403, 429}:
            remaining = response.headers.get("X-RateLimit-Remaining")
            reset = response.headers.get("X-RateLimit-Reset")
            if response.status_code == 429 or remaining == "0":
                retry_after = response.headers.get("Retry-After") or reset
                message = "GitHub API rate limit reached."
                if retry_after:
                    message += f" Retry after {retry_after} seconds."
                if not self.token:
                    message += " Authorizing GitHub increases the available API limit."
                raise GitHubAPIError(message, 429)
            raise GitHubAPIError("GitHub denied this request. Check repository permissions.", 403)
        if response.status_code == 404:
            raise GitHubAPIError(
                "GitHub profile or repository was not found or is not accessible.", 404
            )
        if response.status_code >= 500:
            raise GitHubAPIError("GitHub is temporarily unavailable.", 502)
        if response.status_code >= 400:
            raise GitHubAPIError(
                f"GitHub rejected the request (HTTP {response.status_code}).",
                response.status_code,
            )
        return response

    def get_json(self, path: str, params: dict | None = None):
        response = self.request(f"{API_ROOT}{path}", params)
        try:
            return response.json()
        except ValueError as error:
            raise GitHubAPIError("GitHub returned an invalid API response.") from error

    def paged(self, path: str, params: dict, max_items: int) -> tuple[list, bool]:
        next_url = f"{API_ROOT}{path}"
        next_params = dict(params)
        items = []
        truncated = False
        while next_url:
            response = self.request(next_url, next_params)
            try:
                page = response.json()
            except ValueError as error:
                raise GitHubAPIError("GitHub returned an invalid API response.") from error
            if not isinstance(page, list):
                raise GitHubAPIError("GitHub returned an unexpected repository list.")
            items.extend(page[: max_items - len(items)])
            if len(items) >= max_items:
                truncated = bool(response.links.get("next"))
                break
            next_link = response.links.get("next", {}).get("url")
            if next_link:
                parsed = urlparse(next_link)
                if parsed.scheme != "https" or parsed.hostname != "api.github.com":
                    raise GitHubAPIError("GitHub returned an unsafe pagination URL.")
            next_url = next_link
            next_params = {}
        return items, truncated

    def public_profile(self, username: str) -> dict:
        profile = self.get_json(f"/users/{quote(username, safe='')}")
        return {
            "username": profile.get("login"),
            "name": profile.get("name"),
            "bio": profile.get("bio"),
            "profile_url": profile.get("html_url"),
            "avatar_url": profile.get("avatar_url"),
            "public_repositories": profile.get("public_repos", 0),
            "followers": profile.get("followers", 0),
            "following": profile.get("following", 0),
            "created_at": profile.get("created_at"),
            "location": profile.get("location"),
        }

    @staticmethod
    def repository_summary(repo: dict) -> dict:
        license_info = repo.get("license") or {}
        owner = repo.get("owner") or {}
        return {
            "name": repo.get("name"),
            "full_name": repo.get("full_name"),
            "owner": owner.get("login"),
            "description": repo.get("description"),
            "url": repo.get("html_url"),
            "language": repo.get("language"),
            "languages": [repo["language"]] if repo.get("language") else [],
            "stars": repo.get("stargazers_count", 0),
            "forks": repo.get("forks_count", 0),
            "topics": repo.get("topics", []),
            "created_at": repo.get("created_at"),
            "updated_at": repo.get("updated_at"),
            "default_branch": repo.get("default_branch"),
            "license": license_info.get("spdx_id"),
            "is_fork": bool(repo.get("fork")),
            "is_private": bool(repo.get("private")),
            "archived": bool(repo.get("archived")),
        }

    def profile_bundle(self, username: str) -> dict:
        profile = self.public_profile(username)
        repository_items, truncated = self.paged(
            f"/users/{quote(username, safe='')}/repos",
            {"type": "owner", "sort": "updated", "direction": "desc", "per_page": 100},
            MAX_PROFILE_REPOSITORIES,
        )
        repositories = [self.repository_summary(item) for item in repository_items]
        activity = {"sampled_public_events": None, "note": "GitHub's REST API does not expose a lifetime contribution total."}
        try:
            events = self.get_json(
                f"/users/{quote(username, safe='')}/events/public",
                {"per_page": 100},
            )
            if isinstance(events, list):
                activity = {
                    "sampled_public_events": len(events),
                    "latest_public_event": events[0].get("created_at") if events else None,
                    "note": "Recent public events only; this is not a contribution total.",
                }
        except GitHubAPIError as error:
            if error.status_code not in {403, 404, 429}:
                raise
        return {
            "profile": profile,
            "repositories": repositories,
            "repositories_truncated": truncated,
            "public_activity": activity,
        }

    def _read_text_file(self, owner: str, repo: str, path: str, size: int) -> str | None:
        if size > MAX_FILE_BYTES:
            return None
        encoded_path = quote(path, safe="/")
        try:
            item = self.get_json(
                f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{encoded_path}"
            )
        except GitHubAPIError as error:
            if error.status_code == 404:
                return None
            raise
        content = item.get("content")
        if item.get("encoding") != "base64" or not isinstance(content, str):
            return None
        try:
            return base64.b64decode(content, validate=False).decode("utf-8", errors="replace")
        except (ValueError, UnicodeDecodeError):
            return None

    def repository_analysis(self, repository_url: str) -> dict:
        owner, repo_name = parse_github_url(repository_url, require_repository=True)
        repository_path = f"/repos/{quote(owner, safe='')}/{quote(repo_name, safe='')}"
        repository = self.get_json(repository_path)
        languages = self.get_json(f"{repository_path}/languages")
        branch = quote(repository.get("default_branch") or "main", safe="/")
        tree_response = self.get_json(f"{repository_path}/git/trees/{branch}", {"recursive": "1"})
        all_tree_items = tree_response.get("tree", [])
        tree_items = [
            item for item in all_tree_items
            if item.get("type") == "blob"
            and not any(part.lower() in _SKIP_PARTS for part in item.get("path", "").split("/"))
        ]
        structure = [item["path"] for item in tree_items[:200] if item.get("path")]

        readme_item = None
        try:
            readme_item = self.get_json(f"{repository_path}/readme")
        except GitHubAPIError as error:
            if error.status_code != 404:
                raise

        candidates = []
        if readme_item:
            candidates.append(readme_item)
        manifests = [
            item for item in tree_items
            if item.get("path", "").rsplit("/", 1)[-1].lower() in _MANIFESTS
        ]
        manifests.sort(key=lambda item: (item["path"].count("/"), item["path"].lower()))
        candidates.extend(manifests)
        sources = [
            item for item in tree_items
            if any(item.get("path", "").lower().endswith(ext) for ext in _SOURCE_EXTENSIONS)
            and not re.search(r"(^|/)(test|tests|spec|specs)(/|\.|$)", item["path"].lower())
        ]
        sources.sort(
            key=lambda item: (
                0 if item["path"].rsplit("/", 1)[-1].lower() in {"main.py", "app.py", "index.js", "index.ts"} else 1,
                item["path"].count("/"),
                item["path"].lower(),
            )
        )
        candidates.extend(sources)

        evidence_files = []
        seen_paths = set()
        total_characters = 0
        for item in candidates:
            path = item.get("path")
            if not path or path in seen_paths or len(evidence_files) >= MAX_ANALYSIS_FILES:
                continue
            seen_paths.add(path)
            content = self._read_text_file(
                owner, repo_name, path, item.get("size", 0)
            )
            if content is None:
                continue
            remaining = MAX_ANALYSIS_CHARACTERS - total_characters
            if remaining <= 0:
                break
            content = content[:remaining]
            total_characters += len(content)
            evidence_files.append({"path": path, "content": content})

        summary = self.repository_summary(repository)
        summary["languages"] = sorted(languages, key=lambda language: languages[language], reverse=True)
        summary["language_bytes"] = languages
        return {
            "repository": summary,
            "structure": structure,
            "tree_truncated": bool(tree_response.get("truncated")),
            "evidence_files": evidence_files,
            "extraction": {
                "files_analyzed": len(evidence_files),
                "characters_analyzed": total_characters,
                "file_limit": MAX_ANALYSIS_FILES,
                "source_code_executed": False,
            },
        }


def get_profile_bundle(profile_url: str, token: str | None = None) -> dict:
    username, repository = parse_github_url(profile_url)
    if repository:
        raise ValueError("Enter a profile URL here; use the repository field for a project URL.")
    cache_key = ("profile", username.lower())
    if not token:
        cached = _cache_read(cache_key)
        if cached is not None:
            return cached
    result = GitHubClient(token).profile_bundle(username)
    if not token:
        _cache_write(cache_key, result)
    return result


def get_public_profile(username: str, token: str | None = None) -> dict:
    if not _NAME_PATTERN.fullmatch(username):
        raise ValueError("Invalid GitHub username.")
    return GitHubClient(token).public_profile(username)


def get_repository_analysis(repository_url: str, token: str | None = None) -> dict:
    owner, repo = parse_github_url(repository_url, require_repository=True)
    cache_key = ("repository", owner.lower(), repo.lower())
    if not token:
        cached = _cache_read(cache_key)
        if cached is not None:
            return cached
    result = GitHubClient(token).repository_analysis(repository_url)
    if not token and not result["repository"]["is_private"]:
        _cache_write(cache_key, result)
    return result


def get_repository_summary(repository_url: str, token: str | None = None) -> dict:
    owner, repo = parse_github_url(repository_url, require_repository=True)
    client = GitHubClient(token)
    metadata = client.get_json(
        f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    )
    return client.repository_summary(metadata)
