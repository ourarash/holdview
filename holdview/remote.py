"""``holdview serve --remote``: open this Holdview on your phone over Tailscale.

Holdview opens a second loopback listener just for the phone and runs
``tailscale serve`` in the foreground, pointed at it. Serve gives the phone
an ``https://<laptop>.<tailnet>.ts.net`` address and adds the caller's
Tailscale login to every request (replacing any the caller sent), so the
phone listener only has to check that the login is the laptop's own.

Holdview owns only its own serve mapping: it refuses to start if its chosen HTTPS port is
already served, and stops serve with SIGINT on exit so serve removes its own
mapping. It never runs ``tailscale serve reset`` or ``--bg``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

MAC_APP_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
LOGIN_HEADER = "Tailscale-User-Login"
ADMIN_MACHINES_URL = "https://login.tailscale.com/admin/machines"

#: Routes that act on the laptop itself (Finder, the default app, a sign-in
#: window, the privacy password), refused from the phone.
LAPTOP_ONLY_PATHS = frozenset({
    "/api/files/reveal",
    "/api/export/open",
    "/api/export/reveal",
    "/api/discuss/claude/login",
    "/api/privacy/password",
})


class RemoteError(RuntimeError):
    """Remote mode cannot start; the message says what to do, in one sentence."""


def find_tailscale(which: Callable[[str], str | None] = shutil.which) -> str:
    found = which("tailscale")
    if found:
        return found
    if Path(MAC_APP_CLI).is_file():
        return MAC_APP_CLI
    raise RemoteError(
        "Tailscale is not installed: install it from tailscale.com/download, "
        "sign in, then run holdview serve --remote again."
    )


def _run_json(cli: str, *args: str) -> Any:
    try:
        done = subprocess.run(
            [cli, *args, "--json"], capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RemoteError(f"Could not run tailscale {' '.join(args)}: {exc}.") from exc
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        reason = detail[0] if detail else f"exit code {done.returncode}"
        raise RemoteError(f"tailscale {' '.join(args)} failed ({reason}); is Tailscale running and signed in?")
    try:
        return json.loads(done.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RemoteError(f"tailscale {' '.join(args)} gave output Holdview could not read.") from exc


@dataclass(frozen=True)
class Identity:
    """The laptop on the tailnet: its HTTPS name and its owner's login."""

    dns_name: str
    login: str
    https_port: int = 443

    @property
    def url(self) -> str:
        return f"https://{self.dns_name}" + (f":{self.https_port}" if self.https_port != 443 else "")


def identity_from_status(status: Mapping[str, Any]) -> Identity:
    """The laptop's name and login from ``tailscale status --json``, or why remote can't run."""
    if status.get("BackendState") not in (None, "Running"):
        raise RemoteError("Tailscale is not connected: open Tailscale, sign in, then try again.")
    me = status.get("Self") or {}
    if me.get("Tags"):
        raise RemoteError(
            "This Mac is a tagged Tailscale device, so it has no login for the phone "
            "to match: remove its tags in the Tailscale admin console."
        )
    dns = str(me.get("DNSName") or "").rstrip(".").lower()
    if not dns:
        raise RemoteError("Tailscale gave this Mac no name: turn on MagicDNS in the Tailscale admin console.")
    if not status.get("CertDomains"):
        raise RemoteError(
            "HTTPS is off for your tailnet: turn on HTTPS Certificates under DNS "
            "in the Tailscale admin console, then try again."
        )
    users = status.get("User") or {}
    user = users.get(str(me.get("UserID"))) or {}
    login = str(user.get("LoginName") or "").strip().lower()
    if not login:
        raise RemoteError("Tailscale gave no login for this Mac: sign in to Tailscale, then try again.")
    return Identity(dns_name=dns, login=login)


def serve_config_in_use(config: Mapping[str, Any], https_port: int = 443) -> bool:
    """Whether ``tailscale serve status --json`` shows the chosen HTTPS port already served."""
    if str(https_port) in (config.get("TCP") or {}):
        return True
    if any(str(host).endswith(":"+str(https_port)) for host in (config.get("Web") or {})):
        return True
    # Funnel or serve for another node name (a Services setup) still holds 443.
    return any(serve_config_in_use(sub, https_port)
               for group in ("Services", "Foreground")
               for sub in (config.get(group) or {}).values() if isinstance(sub, Mapping))


def _authority_host(value: str) -> tuple[str, int | None] | None:
    try:
        parsed = urlparse(value if "://" in value else f"https://{value}")
        port = parsed.port
    except ValueError:
        return None
    return (parsed.hostname or "").lower(), port


class RemoteGate:
    """Decides whether a request on the phone listener may proceed.

    Every request must carry exactly one ``Tailscale-User-Login`` equal to the
    laptop's own login, and name the laptop's ``.ts.net`` address. A missing
    header never counts as the laptop: serve sends none for tagged devices.
    """

    def __init__(self, identity: Identity):
        self.identity = identity

    def _names_laptop(self, value: str, scheme_required: bool) -> bool:
        if scheme_required and not value.lower().startswith("https://"):
            return False
        parsed = _authority_host(value)
        if parsed is None:
            return False
        host, port = parsed
        return host == self.identity.dns_name and (port or 443) == self.identity.https_port

    def allows(self, headers: Any) -> bool:
        get_all = getattr(headers, "get_all", None)
        logins = get_all(LOGIN_HEADER) if get_all else (
            [headers[LOGIN_HEADER]] if LOGIN_HEADER in headers else None
        )
        if not logins or len(logins) != 1:
            return False
        if str(logins[0]).strip().lower() != self.identity.login:
            return False
        host = headers.get("Host", "")
        if not self._names_laptop(host, scheme_required=False):
            # Serve may pass its own loopback backend Host and the real one in
            # X-Forwarded-Host; trust that only in that case.
            loopback = (_authority_host(host) or ("", None))[0] in {"127.0.0.1", "localhost", "::1"}
            forwarded = headers.get("X-Forwarded-Host", "")
            if not loopback or not forwarded or not self._names_laptop(forwarded, scheme_required=False):
                return False
        origin = headers.get("Origin", "")
        return not origin or self._names_laptop(origin, scheme_required=True)


_SERVE_COMMAND = re.compile(r"\bserve --https=(\d+) http://127\.0\.0\.1:(\d+)$")


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def orphaned_serves(ps_output: str, port_open: Callable[[int], bool] = _port_open, *, https_port: int = 443) -> list[int]:
    """Process ids of serves a dead holdview serve --remote left behind.

    Only the exact command Holdview runs counts, adopted by init (its
    holdview is gone) and pointing at a port nothing listens on any more.
    """
    found = []
    for line in ps_output.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        pid, ppid, command = int(parts[0]), int(parts[1]), parts[2].strip()
        match = _SERVE_COMMAND.search(command)
        if match and int(match.group(1)) == https_port and ppid == 1 and "ailscale" in command and not port_open(int(match.group(2))):
            found.append(pid)
    return found


def stop_orphaned_serves(cli: str, https_port: int = 443) -> bool:
    """Stop serves left behind by a dead holdview serve --remote; whether any were."""
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    pids = orphaned_serves(ps.stdout, https_port=https_port)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGINT)
        except OSError:
            continue
    if pids:
        time.sleep(2)
    return bool(pids)


def owned_serve_pids(ps_output: str, https_port: int, backend_port: int) -> list[int]:
    """Also find the CLI child launched by the macOS app wrapper, by exact target."""
    found = []
    for line in ps_output.splitlines():
        parts = line.split(None, 2)
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        match = _SERVE_COMMAND.search(parts[2])
        if match and 'ailscale' in parts[2] and (int(match[1]), int(match[2])) == (https_port, backend_port):
            found.append(int(parts[0]))
    return found


class RemoteSession:
    """Runs ``tailscale serve`` (and ``caffeinate`` on a Mac) for one Holdview."""

    def __init__(self, cli: str, identity: Identity):
        self.cli = cli
        self.identity = identity
        self.gate = RemoteGate(identity)
        self._serve: subprocess.Popen[bytes] | None = None
        self._awake: subprocess.Popen[bytes] | None = None
        self._backend_port: int | None = None
        self.phones = 0
        #: When a phone last reached Holdview (epoch seconds), kept in memory.
        self.last_seen: float | None = None
        self.last_log = ""
        self._lock = threading.Lock()

    @classmethod
    def prepare(cls, https_port: int = 443) -> "RemoteSession":
        """Check Tailscale is ready and the selected HTTPS port is free, without changing anything."""
        if type(https_port) is not int or not 1 <= https_port <= 65535:
            raise RemoteError('This needs an HTTPS port from 1 to 65535')
        cli = find_tailscale()
        identity = identity_from_status(_run_json(cli, "status"))
        identity = Identity(identity.dns_name, identity.login, https_port)
        if serve_config_in_use(_run_json(cli, "serve", "status"), https_port):
            raise RemoteError(
                f"Tailscale is already serving HTTPS port {https_port} on this Mac (maybe another "
                "holdview serve --remote): stop it, or see `tailscale serve status`."
            )
        return cls(cli, identity)

    def start(self, backend_port: int) -> None:
        self._backend_port = backend_port
        try:
            self._start(backend_port)
        except RemoteError as exc:
            # A holdview serve --remote that crashed leaves its serve running and
            # holding 443. Stop such an orphan, and only that, then try once more.
            if f"already serving port {self.identity.https_port}" not in str(exc) or not stop_orphaned_serves(self.cli, self.identity.https_port):
                raise
            self._start(backend_port)

    def _start(self, backend_port: int) -> None:
        self._serve = subprocess.Popen(
            [self.cli, "serve", f"--https={self.identity.https_port}", f"http://127.0.0.1:{backend_port}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        try:
            code = self._serve.wait(timeout=2)
        except subprocess.TimeoutExpired:
            code = None
        if code is None:
            # Keep reading serve's log: an unread pipe fills up and stalls serve.
            threading.Thread(target=self._drain, args=(self._serve,), daemon=True).start()
        if code is not None:
            err = (self._serve.stderr.read().decode("utf-8", "replace") if self._serve.stderr else "").strip()
            self._serve = None
            if "already exists" in err:
                # Foreground serves do not show in `serve status`, so this is
                # where another holdview serve --remote is usually caught.
                raise RemoteError(
                    f"Tailscale is already serving port {self.identity.https_port} on this Mac (maybe another "
                    "holdview serve --remote): stop that one first."
                )
            raise RemoteError(f"tailscale serve stopped at once: {err.splitlines()[-1] if err else code}.")
        caffeinate = shutil.which("caffeinate") if sys.platform == "darwin" else None
        if caffeinate:
            self._awake = subprocess.Popen(
                [caffeinate, "-i", "-w", str(os.getpid())],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

    def _drain(self, proc: "subprocess.Popen[bytes]") -> None:
        stream = proc.stderr
        if stream is None:
            return
        for line in iter(stream.readline, b""):
            self.last_log = line.decode("utf-8", "replace").strip()

    def stop(self) -> None:
        serve, self._serve = self._serve, None
        if serve is not None and serve.poll() is None:
            # SIGINT lets serve remove its own mapping; kill only if it hangs.
            # Windows has no SIGINT to send to another process.
            if os.name == "nt":
                serve.terminate()
            else:
                serve.send_signal(signal.SIGINT)
            try:
                serve.wait(timeout=5)
            except subprocess.TimeoutExpired:
                serve.kill()
                serve.wait(timeout=5)
        backend, self._backend_port = self._backend_port, None
        if backend is not None:
            # Tailscale.app can leave its foreground CLI child behind when the
            # wrapper exits. Stop only this session's exact HTTPS/backend pair.
            try:
                processes = subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, text=True, timeout=3)
                for pid in owned_serve_pids(processes.stdout, self.identity.https_port, backend):
                    try:
                        os.kill(pid, signal.SIGINT)
                    except OSError:
                        pass
            except (OSError, subprocess.TimeoutExpired):
                pass
        awake, self._awake = self._awake, None
        if awake is not None and awake.poll() is None:
            awake.terminate()

    def phone_connected(self, delta: int) -> int:
        with self._lock:
            self.phones = max(0, self.phones + delta)
            self.last_seen = time.time()
            return self.phones

    def seen(self) -> None:
        """A phone request got in: the time the Mac shows as the last visit."""
        self.last_seen = time.time()

    def status(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "url": self.identity.url,
            "phones": self.phones,
            "last_seen": self.last_seen,
        }
