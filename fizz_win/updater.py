import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .logger import get_logger

GITHUB_REPO = "armup31/fizz-rgb-windows"
GITHUB_BRANCH = "main"
COMMIT_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/commits/{GITHUB_BRANCH}"
TREE_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/git/trees/{{tree_sha}}?recursive=1"
ZIP_ARCHIVE_URL = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/{GITHUB_BRANCH}.zip"
COMMIT_MARKER_FILE = ".fizz-commit"

IS_WINDOWS = sys.platform == "win32"
_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
_log = get_logger("updater")


def _default_fetch_json(url: str, timeout: float = 6.0) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "fizz-rgb-windows",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _default_download_file(url: str, dest: Path, timeout: float = 30.0) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "fizz-rgb-windows"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def _git_blob_sha(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


class GitHubUpdater:
    def __init__(
        self,
        app_dir: Optional[Path] = None,
        fetch_json: Callable[[str], dict] = _default_fetch_json,
        download_file: Callable[[str, Path], None] = _default_download_file,
    ) -> None:
        self.app_dir = (app_dir or Path(__file__).resolve().parent.parent).resolve()
        self._fetch_json = fetch_json
        self._download_file = download_file
        self._lock = threading.Lock()
        self._checking = False
        self._updating = False
        self._checked = False
        self._available = False
        self._local_sha: Optional[str] = None
        self._remote_sha: Optional[str] = None
        self._message: str = ""
        self._date: str = ""
        self._url: str = f"https://github.com/{GITHUB_REPO}"
        self._error: Optional[str] = None
        self._pending_apply: Optional[tuple[str, list[tuple[str, str]], Optional[str]]] = None

    def consume_pending_apply(self) -> Optional[tuple[str, list[tuple[str, str]], Optional[str]]]:
        with self._lock:
            pending = self._pending_apply
            self._pending_apply = None
            return pending

    def _is_git_repo(self) -> bool:
        return (self.app_dir / ".git").exists() and shutil.which("git") is not None

    def _run_git(self, *args: str, timeout: float = 20.0) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=str(self.app_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_SUBPROCESS_FLAGS,
        )

    def _read_local_sha(self) -> Optional[str]:
        if self._is_git_repo():
            try:
                res = self._run_git("rev-parse", "HEAD", timeout=5.0)
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip()
            except Exception:
                pass
        marker = self.app_dir / COMMIT_MARKER_FILE
        if marker.exists():
            try:
                sha = marker.read_text(encoding="utf-8").strip()
                if sha:
                    return sha
            except Exception:
                pass
        return None

    def _git_contains_commit(self, sha: str) -> bool:
        if not self._is_git_repo():
            return False
        try:
            res = self._run_git("merge-base", "--is-ancestor", sha, "HEAD", timeout=5.0)
            return res.returncode == 0
        except Exception:
            return False

    def _zip_install_matches_tree(self, tree_sha: str) -> bool:
        """Compare core local files against the remote git tree for first-run ZIP installs."""
        if not tree_sha:
            return False
        try:
            tree = self._fetch_json(TREE_API_URL.format(tree_sha=tree_sha))
            entries = tree.get("tree", [])
            checked_any = False
            for entry in entries:
                if entry.get("type") != "blob":
                    continue
                rel = str(entry.get("path", ""))
                if not (rel.startswith("fizz_win/") and (rel.endswith(".py") or rel.endswith(".html"))):
                    continue
                local_file = self.app_dir / rel
                if not local_file.exists():
                    return False
                raw = local_file.read_bytes()
                expected = entry.get("sha")
                if _git_blob_sha(raw) != expected and _git_blob_sha(raw.replace(b"\r\n", b"\n")) != expected:
                    return False
                checked_any = True
            return checked_any
        except Exception:
            return False

    def _write_commit_marker(self, sha: str) -> None:
        if self._is_git_repo() or not sha:
            return
        try:
            (self.app_dir / COMMIT_MARKER_FILE).write_text(sha + "\n", encoding="utf-8")
        except Exception:
            pass

    def status(self, dismissed_sha: Optional[str] = None) -> dict:
        with self._lock:
            remote = self._remote_sha
            available = self._available
            dismissed = bool(available and remote and dismissed_sha and dismissed_sha == remote)
            return {
                "checking": self._checking,
                "checked": self._checked,
                "updating": self._updating,
                "available": available,
                "dismissed": dismissed,
                "localSha": self._local_sha[:7] if self._local_sha else None,
                "remoteSha": remote[:7] if remote else None,
                "remoteShaFull": remote,
                "message": self._message,
                "date": self._date,
                "url": self._url,
                "method": "git" if self._is_git_repo() else "zip",
                "error": self._error,
            }

    def check_async(self) -> None:
        with self._lock:
            if self._checking or self._updating:
                return
        threading.Thread(target=self.check, name="fizz-update-check", daemon=True).start()

    def check(self) -> dict:
        with self._lock:
            if self._checking:
                return self.status()
            self._checking = True
            self._error = None

        try:
            data = self._fetch_json(COMMIT_API_URL)
            remote_sha = str(data.get("sha", "")).strip()
            if not remote_sha:
                raise RuntimeError("Invalid response from GitHub")

            commit_obj = data.get("commit", {}) if isinstance(data.get("commit"), dict) else {}
            full_msg = str(commit_obj.get("message", "")).strip()
            first_line = full_msg.splitlines()[0].strip() if full_msg else "New update available"
            date = str((commit_obj.get("committer") or {}).get("date", ""))
            html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}")
            tree_sha = str((commit_obj.get("tree") or {}).get("sha", ""))

            local_sha = self._read_local_sha()
            if local_sha == remote_sha:
                available = False
            elif local_sha and self._git_contains_commit(remote_sha):
                # Local branch already has remote_sha (e.g. unpushed local commits)
                available = False
            elif local_sha is None and not self._is_git_repo() and self._zip_install_matches_tree(tree_sha):
                self._write_commit_marker(remote_sha)
                local_sha = remote_sha
                available = False
            else:
                available = True

            with self._lock:
                self._local_sha = local_sha
                self._remote_sha = remote_sha
                self._message = first_line
                self._date = date
                self._url = html_url
                self._available = available
                self._checked = True
                self._error = None
        except Exception as exc:
            with self._lock:
                self._checked = True
                self._error = f"Update check failed: {exc}"
        finally:
            with self._lock:
                self._checking = False

        return self.status()

    def _apply_via_git(self) -> Optional[str]:
        fetch = self._run_git("fetch", "origin", GITHUB_BRANCH, timeout=25.0)
        if fetch.returncode != 0:
            raise RuntimeError(fetch.stderr.strip() or "git fetch failed")
        pull = self._run_git("pull", "--ff-only", "origin", GITHUB_BRANCH, timeout=25.0)
        if pull.returncode != 0:
            raise RuntimeError(pull.stderr.strip() or "git pull --ff-only failed (local changes present)")
        return self._read_local_sha()

    def _apply_via_zip(self, remote_sha: Optional[str]) -> Optional[str]:
        with tempfile.TemporaryDirectory(prefix="fizz-update-") as td:
            td_path = Path(td)
            zip_path = td_path / "update.zip"
            self._download_file(ZIP_ARCHIVE_URL, zip_path)

            extract_dir = td_path / "extracted"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            roots = [p for p in extract_dir.iterdir() if p.is_dir()]
            if len(roots) != 1:
                raise RuntimeError("Unexpected GitHub archive structure")
            src_root = roots[0]

            if not (src_root / "fizz_win" / "__init__.py").exists() or not (src_root / "launcher.pyw").exists():
                raise RuntimeError("Downloaded archive is missing core app files")

            deferred: list[tuple[str, str]] = []
            pending_dir: Optional[Path] = None
            for src_file in src_root.rglob("*"):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(src_root)
                if ".git" in rel.parts:
                    continue
                dst_file = self.app_dir / rel
                # Skip identical files so locked unchanged assets (fonts, icons) are never rewritten
                if dst_file.exists():
                    try:
                        if dst_file.stat().st_size == src_file.stat().st_size and dst_file.read_bytes() == src_file.read_bytes():
                            continue
                    except OSError:
                        pass
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(src_file, dst_file)
                except OSError as exc:
                    if getattr(exc, "winerror", None) == 32 or isinstance(exc, PermissionError):
                        if pending_dir is None:
                            pending_dir = Path(tempfile.mkdtemp(prefix="fizz-pending-"))
                        staged = pending_dir / rel
                        staged.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_file, staged)
                        deferred.append((str(staged), str(dst_file)))
                        _log.warning("Deferred locked update file %s: %s", rel, exc)
                    else:
                        raise

        if deferred and pending_dir is not None:
            marker_path = str(self.app_dir / COMMIT_MARKER_FILE) if remote_sha and not self._is_git_repo() else None
            with self._lock:
                self._pending_apply = (str(pending_dir), deferred, marker_path)
        elif remote_sha:
            self._write_commit_marker(remote_sha)
        return remote_sha

    def apply(self) -> dict:
        with self._lock:
            if self._updating:
                return {"ok": False, "error": "Update already in progress"}
            self._updating = True
            self._error = None
            target_sha = self._remote_sha

        try:
            if not target_sha:
                # Fetch remote SHA if apply is invoked before check()
                data = self._fetch_json(COMMIT_API_URL)
                target_sha = str(data.get("sha", "")).strip() or None

            if self._is_git_repo():
                new_sha = self._apply_via_git()
            else:
                new_sha = self._apply_via_zip(target_sha)

            with self._lock:
                self._local_sha = new_sha or target_sha
                if target_sha:
                    self._remote_sha = target_sha
                self._available = False
                self._error = None
                return {
                    "ok": True,
                    "localSha": self._local_sha[:7] if self._local_sha else None,
                    "method": "git" if self._is_git_repo() else "zip",
                }
        except Exception as exc:
            err_msg = str(exc)
            _log.error("Update apply failed: %s", err_msg)
            with self._lock:
                self._error = err_msg
            return {"ok": False, "error": err_msg}
        finally:
            with self._lock:
                self._updating = False
