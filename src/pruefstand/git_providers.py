"""Read-only merge-request sources (cf. PR-Agent's git_providers).

PR-Agent providers can also publish comments. Prüfstand providers expose read
methods only; there is deliberately no publish/comment API.
"""

from __future__ import annotations

import os
import re
import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from .integrations import IntegrationError, fetch_gitlab_mr
from .pr_processing import MAX_DIFF_CHARS

_SHA = re.compile(r"^[0-9a-fA-F]{7,64}$")


@dataclass(frozen=True)
class MergeRequest:
    project: str
    commit_sha: str
    diff: str
    title: str = ""
    description: str = ""
    source_branch: str = ""
    target_branch: str = ""


class GitProvider(ABC):
    @abstractmethod
    def get_merge_request(self) -> MergeRequest:
        """Return an immutable snapshot of the merge request."""


def parse_gitlab_mr_url(url: str) -> tuple[str, str, str]:
    """Split ``<PRUEFSTAND_GITLAB_URL>/group/project/-/merge_requests/12`` into (base, project, iid).

    The URL must start with the configured GitLab instance URL, so a read-only
    or CI job token is never sent to a host taken from untrusted input.
    """
    configured = os.getenv("PRUEFSTAND_GITLAB_URL", "").rstrip("/")
    if not configured:
        raise IntegrationError("PRUEFSTAND_GITLAB_URL must be configured to review an MR URL")
    if not url.startswith(configured + "/"):
        raise IntegrationError("merge request URL does not belong to the configured GitLab instance")
    rest = url[len(configured) + 1:]
    match = re.fullmatch(r"(?P<project>[^?#]+?)/-/merge_requests/(?P<iid>[1-9][0-9]*)/?", rest)
    if not match:
        raise IntegrationError("unsupported merge request URL; expected .../group/project/-/merge_requests/<iid>")
    return configured, urllib.parse.unquote(match["project"]), match["iid"]


class GitLabProvider(GitProvider):
    """Reads one MR via the GitLab v4 API with a read-only token from the environment."""

    def __init__(self, base_url: str, project: str, iid: str) -> None:
        self.base_url, self.project, self.iid = base_url, project, iid

    @classmethod
    def from_url(cls, url: str) -> "GitLabProvider":
        return cls(*parse_gitlab_mr_url(url))

    @classmethod
    def from_env(cls) -> "GitLabProvider":
        values = [os.getenv(name, "") for name in
                  ("PRUEFSTAND_GITLAB_URL", "PRUEFSTAND_GITLAB_PROJECT", "PRUEFSTAND_GITLAB_MR_IID")]
        if not all(values):
            raise IntegrationError("GitLab URL, project and MR IID must be configured")
        return cls(*values)

    def get_merge_request(self) -> MergeRequest:
        token = os.getenv("PRUEFSTAND_GITLAB_TOKEN", "")
        job_token = False
        if not token:
            token = os.getenv("CI_JOB_TOKEN", "")
            job_token = bool(token)
        if not token:
            raise IntegrationError("a read-only GitLab token must be configured")
        snap = fetch_gitlab_mr(self.base_url, self.project, self.iid, token, job_token=job_token)
        return MergeRequest(project=self.project, commit_sha=snap["sha"], diff=snap["diff"],
                            title=snap["title"], description=snap["description"],
                            source_branch=snap["source_branch"], target_branch=snap["target_branch"])


class LocalDiffProvider(GitProvider):
    """Reads a unified diff file (cf. PR-Agent's local provider); nothing is executed."""

    def __init__(self, diff_path: Path, *, project: str, commit_sha: str,
                 title: str = "", description: str = "") -> None:
        if not _SHA.fullmatch(commit_sha):
            raise ValueError("commit must be a 7–64 character hexadecimal SHA")
        self.diff_path, self.project, self.commit_sha = diff_path, project, commit_sha.lower()
        self.title, self.description = title, description

    def get_merge_request(self) -> MergeRequest:
        with self.diff_path.open("r", encoding="utf-8") as handle:
            diff = handle.read(MAX_DIFF_CHARS + 1)
        if len(diff) > MAX_DIFF_CHARS:
            raise ValueError(f"diff exceeds {MAX_DIFF_CHARS} characters")
        return MergeRequest(project=self.project, commit_sha=self.commit_sha, diff=diff,
                            title=self.title, description=self.description)


_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@{}~^-]{0,199}$")
# Neutralise repository-controlled git features that could execute programs:
# external diff drivers, textconv filters, fsmonitor hooks and pagers.
_SAFE_GIT = ("git", "-c", "core.fsmonitor=false", "-c", "diff.external=", "-c", "core.pager=cat",
             "--no-pager")


class LocalGitProvider(GitProvider):
    """Reads ``git diff <base>...HEAD`` from a local checkout (cf. PR-Agent's local provider).

    Only read-only git plumbing runs; external diff and textconv drivers are
    disabled. Nothing from the checkout is executed by Prüfstand.
    """

    def __init__(self, repo: Path, *, base: str = "main", project: str = "", timeout: int = 30) -> None:
        if not _REF.fullmatch(base) or base.startswith("-") or ".." in base:
            raise ValueError("base must be a plain git ref, e.g. main or origin/main")
        self.repo, self.base, self.timeout = repo.resolve(), base, timeout
        self.project = project or self.repo.name

    def _git(self, *args: str, limit: int = 100_000) -> str:
        import subprocess  # local import: only this provider spawns a process

        try:
            completed = subprocess.run([*_SAFE_GIT, *args], cwd=self.repo, capture_output=True,
                                       timeout=self.timeout, check=False,
                                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EXTERNAL_DIFF": "",
                                            "GIT_PAGER": "cat"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise IntegrationError(f"git is unavailable ({type(exc).__name__})") from None
        if completed.returncode != 0:
            raise IntegrationError(f"git {args[0]} failed with exit code {completed.returncode}")
        if len(completed.stdout) > limit:
            raise ValueError(f"git {args[0]} output exceeds {limit} bytes")
        return completed.stdout.decode("utf-8", errors="replace")

    def get_merge_request(self) -> MergeRequest:
        sha = self._git("rev-parse", "--verify", "HEAD^{commit}").strip()
        if not _SHA.fullmatch(sha):
            raise IntegrationError("git did not return a valid HEAD SHA")
        diff = self._git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=3",
                         f"{self.base}...{sha}", "--", limit=MAX_DIFF_CHARS)
        title = self._git("log", "-1", "--format=%s", sha).strip()[:1_000]
        body = self._git("log", "-1", "--format=%b", sha).strip()[:20_000]
        branch = self._git("rev-parse", "--abbrev-ref", "HEAD").strip()[:500]
        return MergeRequest(project=self.project, commit_sha=sha.lower(), diff=diff, title=title,
                            description=body, source_branch=branch, target_branch=self.base)
