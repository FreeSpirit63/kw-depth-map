# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
from threading import Thread
from tkinter import StringVar, messagebox, simpledialog
from urllib.parse import urljoin, urlsplit
import webbrowser

import requests
from urllib3.exceptions import HTTPError

from depth_output import APP_NAME, APP_VERSION, atomic_output


SETTINGS = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DepthMapStudio"
SOURCE_FILE = SETTINGS / "update-source.txt"
CHECK_INTERVAL = 24 * 60 * 60 * 1000
MAX_MANIFEST = 64 * 1024
MAX_INSTALLER = 5 * 1024**3
GITHUB_REPO = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)"
                         r"(?:/releases/latest/download/update\.json)?/?$")
GITHUB_ASSET = re.compile(r"^/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/releases/"
                          r"(?:latest/download|download/v\d{1,3}(?:\.\d{1,3}){1,2}[a-z]?)/[^/]+$")
GITHUB_STORAGE = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
DRIVE_ZIP_LINK = re.compile(
    r"\[Download ZIP\]\((https://drive\.google\.com/file/d/[A-Za-z0-9_-]+/view(?:\?[A-Za-z0-9_=&%.-]+)?)\)",
    re.IGNORECASE,
)


def version_key(value):
    match = re.fullmatch(r"(\d{1,3})\.(\d{1,3})(?:\.(\d{1,3}))?([a-z]?)", value)
    if not match:
        raise ValueError("Unsupported release version.")
    major, minor, patch, suffix = match.groups()
    # Legacy 1.03x means 1.0.3x; keep it older than 1.0.4a.
    return (int(major), int(minor), int(patch), suffix) if patch else (int(major), 0, int(minor), suffix)


def manifest_source(value):
    github = GITHUB_REPO.fullmatch(value)
    if github:
        owner, repository = github.groups()
        if repository not in (".", ".."):
            return f"https://github.com/{owner}/{repository}/releases/latest/download/update.json"
    url = urlsplit(value)
    if url.scheme == "https":
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Enter a direct HTTPS address for update.json.")
        if not url.path.endswith("/update.json"):
            raise ValueError("Enter a GitHub repository URL or an address ending in /update.json.")
        return value
    path = Path(value)
    if not path.is_absolute() or path.name.lower() != "update.json":
        raise ValueError("Enter a GitHub repository URL, an HTTPS URL, or a full Windows path to update.json.")
    return path


@contextmanager
def release_stream(location):
    if isinstance(location, Path):
        with location.open("rb") as file:
            yield file
        return
    original = urlsplit(location)
    github = original.netloc == "github.com" and GITHUB_ASSET.fullmatch(original.path)
    for _ in range(4):
        with requests.get(location, stream=True, timeout=(10, 45), allow_redirects=False) as response:
            if response.status_code == 200:
                response.raw.decode_content = True
                yield response.raw
                return
            if not github or response.status_code not in (301, 302, 303, 307, 308):
                raise OSError(f"The release server returned HTTP {response.status_code}.")
            redirect = urljoin(location, response.headers.get("Location", ""))
            target = urlsplit(redirect)
            same_repository = (
                target.netloc == "github.com"
                and target.path.split("/")[:3] == original.path.split("/")[:3]
                and GITHUB_ASSET.fullmatch(target.path)
                and target.path.rsplit("/", 1)[-1] == original.path.rsplit("/", 1)[-1]
            )
            if target.scheme != "https" or not (same_repository or target.netloc in GITHUB_STORAGE):
                raise OSError("GitHub redirected the update to an unexpected address.")
            location = redirect
    raise OSError("Too many redirects while opening the GitHub release.")


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    size: int
    digest: str
    source: Path | str


@dataclass(frozen=True)
class GitHubRelease:
    version: str
    notes_url: str
    drive_url: str | None


def read_github_release(repository):
    owner, name = repository
    endpoint = f"https://api.github.com/repos/{owner}/{name}/releases/latest"
    with requests.get(endpoint, headers={"Accept": "application/vnd.github+json"},
                      timeout=(10, 20), allow_redirects=False) as response:
        if response.status_code == 404:
            raise OSError("No public release was found. Publish a full release on the configured GitHub repository.")
        if response.status_code != 200:
            raise OSError(f"GitHub returned HTTP {response.status_code} while checking for updates.")
        data = response.json()
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("The GitHub release tag must use a version such as v1.0.4l.")
    version_key(tag[1:])
    body = data.get("body")
    link = DRIVE_ZIP_LINK.search(body) if isinstance(body, str) else None
    notes = f"https://github.com/{owner}/{name}/releases/tag/{tag}"
    return GitHubRelease(tag[1:], notes, link.group(1) if link else None)


def read_release(location):
    with release_stream(location) as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError("The update file is too large.")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("product") != APP_NAME:
        raise ValueError("This update file is not for KWDepthmapStudio.")
    version = data.get("version", "")
    version_key(version)
    name = f"{APP_NAME}-v{version}-Setup.exe"
    size, digest = data.get("size"), data.get("sha256")
    if (data.get("installer") != name or type(size) is not int or not 0 < size <= MAX_INSTALLER
            or not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest)):
        raise ValueError("Invalid installer information in update.json.")
    return Release(version, name, size, digest, location)


def prepare_installer(release):
    if isinstance(release.source, Path):
        source = release.source.with_name(release.name)
    elif github := GITHUB_REPO.fullmatch(release.source):
        owner, repository = github.groups()
        source = f"https://github.com/{owner}/{repository}/releases/download/v{release.version}/{release.name}"
    else:
        source = release.source.rsplit("/", 1)[0] + "/" + release.name
    folder = SETTINGS / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / release.name
    count, digest = 0, sha256()
    with atomic_output(output) as pending, release_stream(source) as incoming, pending.open("wb") as file:
        for block in iter(partial(incoming.read, 1024 * 1024), b""):
            count += len(block)
            if count > release.size:
                raise ValueError("The installer is larger than the release says.")
            digest.update(block)
            file.write(block)
        if count != release.size or digest.hexdigest() != release.digest:
            raise ValueError("Installer verification failed. Setup was not started.")
    return output


class AppUpdates:
    def __init__(self, window, can_prompt, close_app):
        self.window = window
        self.can_prompt = can_prompt
        self.close_app = close_app
        self.results = Queue()
        self.active = False
        self.release = None
        self.status = StringVar(window, value="")
        self.window.after(1000, self.periodic)

    @staticmethod
    def get_source():
        try:
            return SOURCE_FILE.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            if os.name != "nt":
                return ""
            import winreg

            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\KWDepthmapStudio\Updates") as key:
                    value, _kind = winreg.QueryValueEx(key, "DefaultSource")
            except FileNotFoundError:
                return ""
            return value.strip()

    def configure(self):
        if self.active or not self.can_prompt():
            return
        try:
            current = self.get_source()
            chosen = simpledialog.askstring(
                tr("Update source"),
                "Enter the publisher's GitHub repository URL to check release tags, or the HTTPS URL or Windows path to update.json.\n"
                "Leave blank to turn off automatic checks.",
                initialvalue=current, parent=self.window,
            )
            if chosen is None:
                return
            chosen = chosen.strip().strip('"')
            if chosen:
                manifest_source(chosen)
            SOURCE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with atomic_output(SOURCE_FILE) as temp:
                temp.write_text(chosen, encoding="utf-8")
            self.release = None
            self.status.set("Update source saved." if chosen else "Automatic update checks are off.")
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Update source"), str(error), parent=self.window)

    def periodic(self):
        if self.can_prompt():
            self.check(manual=False)
            self.window.after(CHECK_INTERVAL, self.periodic)
        else:
            self.window.after(60_000, self.periodic)

    def check(self, manual=True):
        if self.active or not self.can_prompt():
            return
        try:
            source = self.get_source()
            if not source:
                if manual and messagebox.askyesno(tr("Check for updates"), "No update source is set. Set one now?",
                                                 parent=self.window):
                    self.configure()
                    if self.get_source():
                        self.check()
                return
            location = manifest_source(source)
        except (OSError, ValueError) as error:
            if manual:
                messagebox.showerror(tr("Check for updates"), str(error), parent=self.window)
            return
        self.status.set(tr("Checking for updates…"))
        github = GITHUB_REPO.fullmatch(source)
        if github:
            self.run(read_github_release, github.groups(), manual, self.checked)
        else:
            self.run(read_release, location, manual, self.checked)

    def run(self, task, argument, manual, callback):
        self.active = True

        def work():
            try:
                self.results.put((task(argument), None))
            except (OSError, ValueError, TypeError, requests.RequestException, HTTPError) as error:
                self.results.put((None, str(error)))

        Thread(target=work, daemon=True).start()
        self.window.after(80, self.finish, manual, callback)

    def finish(self, manual, callback):
        try:
            value, error = self.results.get_nowait()
        except Empty:
            self.window.after(80, self.finish, manual, callback)
            return
        self.active = False
        if error is not None:
            self.status.set(tr("Update check or download failed."))
            if manual:
                messagebox.showerror(tr("Software update"), error, parent=self.window)
        else:
            callback(value, manual)

    def checked(self, release, manual):
        if version_key(release.version) <= version_key(APP_VERSION):
            self.status.set(f"v{APP_VERSION} is up to date.")
            if manual:
                messagebox.showinfo(tr("Check for updates"), f"v{APP_VERSION} is up to date.", parent=self.window)
            return
        self.release = release
        self.status.set(f"Update available: v{release.version}.")
        if self.can_prompt():
            self.offer()
        else:
            self.window.after(60_000, self.offer)

    def offer(self):
        if self.release is None:
            return
        if not self.can_prompt() or self.active:
            self.window.after(60_000, self.offer)
            return
        release, self.release = self.release, None
        if isinstance(release, GitHubRelease):
            self.offer_github(release)
            return
        if messagebox.askyesno(
            tr("Update available"),
            f"{APP_NAME} v{release.version} is available ({release.size / 1_000_000:.0f} MB).\n\n"
            "Prepare and verify the installer now?",
            default="no", parent=self.window,
        ):
            self.status.set(f"Preparing v{release.version} installer…")
            self.run(prepare_installer, release, True, self.ready)

    def offer_github(self, release):
        title = "Update available"
        notice = f"{APP_NAME} v{release.version} is available.\n\n"
        if release.drive_url:
            choice = messagebox.askyesnocancel(
                title, notice + "Yes: Open Google Drive to download the ZIP. Extract it, then run Setup.\n"
                "No: View release notes.\nCancel: Later.", default="cancel", parent=self.window,
            )
            url = release.drive_url if choice else release.notes_url
            if choice is None:
                return
        else:
            if not messagebox.askyesno(title, notice + "Open the release page for notes and downloads?",
                                       default="no", parent=self.window):
                return
            url = release.notes_url
        if not webbrowser.open(url):
            messagebox.showinfo(title, f"Open this address in your browser:\n{url}", parent=self.window)

    def ready(self, path, manual):
        self.status.set(tr("Verified installer is ready."))
        if not self.can_prompt():
            self.window.after(60_000, self.ready, path, manual)
            return
        if messagebox.askyesno(
            tr("Install update"),
            "The installer passed verification. Save any open project before continuing.\n\n"
            "Start setup and close KWDepthmapStudio now?",
            default="no", parent=self.window,
        ):
            try:
                subprocess.Popen([str(path)], cwd=path.parent)
            except OSError as error:
                messagebox.showerror(tr("Install update"), str(error), parent=self.window)
                return
            self.close_app()
