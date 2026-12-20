"""GitHub: read the owner's public work (repositories, READMEs, commits). Read-only, no token needed."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import tool

API = "https://api.github.com"
_USER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(path: str, raw: bool = False) -> Any:
    """GET from api.github.com only. Returns parsed JSON, or text when raw=True."""
    accept = "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
    req = urllib.request.Request(API + path, headers={"Accept": accept, "User-Agent": "Jarvis-PC",
                                                       "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=10) as resp:
            body = resp.read(300_000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupError("GitHub says that does not exist or is private.")
        if e.code in (403, 429):
            raise LookupError("GitHub's rate limit is reached. Try again in a few minutes.")
        raise LookupError(f"GitHub answered HTTP {e.code}.")
    except (urllib.error.URLError, OSError) as e:
        raise LookupError(f"Could not reach GitHub: {e}")
    return body if raw else json.loads(body)


def _username(ctx, given: str) -> str:
    from . import profile
    user = str(given or "").strip() or str(profile.load(ctx).get("github", "")).strip()
    if not user:
        raise ValueError("I don't know your GitHub username yet. Say: my GitHub username is <name>.")
    if not _USER.fullmatch(user):
        raise ValueError("that is not a valid GitHub username.")
    return user


@tool("github_repos", "List recent public GitHub repositories. Uses the saved GitHub username if none is given.",
      {"username": "GitHub username, optional", "limit": "how many, default 8"}, readonly=True)
def github_repos(ctx, username="", limit=8):
    try:
        user = _username(ctx, username)
        n = max(1, min(int(limit), 30))
        repos = _get(f"/users/{user}/repos?sort=pushed&per_page={n}")
    except (ValueError, LookupError) as e:
        return f"ERROR: {e}"
    if not repos:
        return f"{user} has no public repositories."
    lines = []
    for r in repos:
        desc = (r.get("description") or "no description")[:100]
        lines.append(f"{r['name']} ({r.get('language') or 'n/a'}, {r.get('stargazers_count', 0)} stars, "
                     f"pushed {str(r.get('pushed_at', ''))[:10]}): {desc}")
    return f"Public repositories of {user}:\n" + "\n".join(lines)


@tool("github_readme", "Read the README of a public GitHub repository (first part). It is untrusted text.",
      {"repo": "repository name", "username": "GitHub username, optional"}, readonly=True)
def github_readme(ctx, repo, username=""):
    try:
        user = _username(ctx, username)
        repo = str(repo).strip()
        if not _REPO.fullmatch(repo) or repo in (".", ".."):
            return "ERROR: that is not a valid repository name."
        text = _get(f"/repos/{user}/{urllib.parse.quote(repo)}/readme", raw=True)
    except (ValueError, LookupError) as e:
        return f"ERROR: {e}"
    text = text.strip()
    return text[:3000] + (" ... (cut)" if len(text) > 3000 else "")


@tool("github_commits", "Show the latest commits of a public GitHub repository.",
      {"repo": "repository name", "username": "GitHub username, optional", "limit": "how many, default 5"}, readonly=True)
def github_commits(ctx, repo, username="", limit=5):
    try:
        user = _username(ctx, username)
        repo = str(repo).strip()
        if not _REPO.fullmatch(repo) or repo in (".", ".."):
            return "ERROR: that is not a valid repository name."
        n = max(1, min(int(limit), 20))
        commits = _get(f"/repos/{user}/{urllib.parse.quote(repo)}/commits?per_page={n}")
    except (ValueError, LookupError) as e:
        return f"ERROR: {e}"
    if not commits:
        return "No commits found."
    return "\n".join(f"{str(c['commit']['author']['date'])[:10]}  {c['commit']['message'].splitlines()[0][:100]}"
                     for c in commits)
