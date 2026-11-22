#!/usr/bin/env python3
"""Tell rozi which conversation each Antigravity CLI pane is in, so a restore reopens it.

A running `agy` holds `presence/<conversation-id>.lock` open, under its own state directory, for
exactly as long as it has that conversation on screen: it takes the lock for a new conversation as
soon as `/clear` starts one, and `agy --conversation <id>` takes it for a resumed one. Which file
the process holds open is the one thing read here; the file itself is never opened.

The conversation is reported with `rozi agents report --native-session` and no state, which claims
nothing: rozi's screen detection keeps reading the pane.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

VERSION = "0.1.0"
ROZI = os.environ.get("ROZI_BIN", "rozi")
AGENT = "antigravity"
CAPABILITY = "agent-session-reports"
COMMAND_TIMEOUT = 10
# A report rozi already has changes nothing, so an unchanged conversation is only repeated this
# often: enough for a pane rozi forgot about, such as one whose agent restarted between two polls.
REPEAT_SECONDS = 30
CONVERSATION_LOCK = re.compile(
    r"[/\\]presence[/\\]([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.lock$"
)


def log(message: str) -> None:
    print(f"antigravity-rozi-sessions: {message}", file=sys.stderr, flush=True)


@dataclass(frozen=True)
class Pane:
    """A pane of the session on screen whose agent rozi reads as Antigravity."""

    pane_id: int
    # The session the pane belongs to. A report naming it reaches that pane even when the window
    # switched sessions since the listing.
    instance: str
    foreground_pid: int

    @property
    def key(self) -> tuple[str, int]:
        return self.instance, self.pane_id


def parse_panes(payload: object) -> list[Pane]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return []
    panes = []
    for value in data:
        if not isinstance(value, dict) or value.get("agent") != AGENT:
            continue
        if value.get("on_screen") is False:
            continue
        pane_id, pid = value.get("id"), value.get("foreground_pid")
        if not isinstance(pane_id, int) or not isinstance(pid, int) or pid <= 0:
            continue
        reference = value.get("agent_ref")
        pane_ref = reference.get("pane") if isinstance(reference, dict) else None
        instance = pane_ref.get("session_instance") if isinstance(pane_ref, dict) else None
        panes.append(Pane(pane_id, instance if isinstance(instance, str) else "", pid))
    return panes


def conversation_in(paths: list[str]) -> str | None:
    """The one conversation whose lock these open files include, or `None` for none or several."""
    found = {match.group(1) for path in paths if (match := CONVERSATION_LOCK.search(path))}
    return found.pop() if len(found) == 1 else None


class Processes:
    """The open files of a pane's foreground job: every process in its process group, because
    `agy` may run under a launcher shim that leads the group."""

    def __init__(self, proc: Path = Path("/proc")) -> None:
        self.proc = proc

    def open_files(self, group: int) -> list[str]:
        if self.proc.is_dir():
            return self.proc_open_files(group)
        return self.lsof_open_files(group)

    def proc_open_files(self, group: int) -> list[str]:
        paths = []
        for entry in self.proc.iterdir():
            if not entry.name.isdigit() or self.process_group(entry) != group:
                continue
            try:
                descriptors = list((entry / "fd").iterdir())
            except OSError:
                continue
            for descriptor in descriptors:
                try:
                    paths.append(os.readlink(descriptor))
                except OSError:
                    continue
        return paths

    @staticmethod
    def process_group(entry: Path) -> int | None:
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            return None
        # The command name is in parentheses and may hold spaces or parentheses itself.
        fields = stat[stat.rfind(")") + 2 :].split()
        try:
            return int(fields[2])
        except (IndexError, ValueError):
            return None

    @staticmethod
    def lsof_open_files(group: int) -> list[str]:
        try:
            result = subprocess.run(
                ["lsof", "-nP", "-g", str(group), "-Fn"],
                text=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=COMMAND_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        return [line[1:] for line in result.stdout.splitlines() if line.startswith("n")]


class Rozi:
    def run(self, args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [ROZI, *args],
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=COMMAND_TIMEOUT,
            check=False,
            env=env,
        )

    def supports_session_reports(self) -> bool:
        try:
            result = self.run(["api", "describe"])
            capabilities = json.loads(result.stdout).get("capabilities", [])
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            return False
        return CAPABILITY in capabilities

    def panes(self) -> list[Pane]:
        try:
            result = self.run(["list-panes", "--format", "json"])
            return parse_panes(json.loads(result.stdout))
        except (OSError, subprocess.SubprocessError, ValueError):
            return []

    def report(self, pane: Pane, conversation: str) -> str | None:
        """Report `conversation` for `pane`; the error text when rozi refused it."""
        env = dict(os.environ)
        env.pop("ROZI_PANE", None)
        if pane.instance:
            env["ROZI_SESSION_INSTANCE"] = pane.instance
        args = ["agents", "report", "--target", str(pane.pane_id), "--agent", AGENT]
        try:
            result = self.run([*args, "--native-session", conversation], env)
        except (OSError, subprocess.SubprocessError) as error:
            return str(error)
        if result.returncode == 0:
            return None
        return result.stderr.strip() or f"exit {result.returncode}"


@dataclass
class Reported:
    pid: int
    conversation: str
    at: float


class Watcher:
    def __init__(self, rozi: Rozi, processes: Processes, clock=time.monotonic) -> None:
        self.rozi = rozi
        self.processes = processes
        self.clock = clock
        self.reported: dict[tuple[str, int], Reported] = {}

    def poll(self) -> None:
        panes = self.rozi.panes()
        now = self.clock()
        for pane in panes:
            conversation = conversation_in(self.processes.open_files(pane.foreground_pid))
            if conversation is None:
                continue
            last = self.reported.get(pane.key)
            if (
                last is not None
                and last.pid == pane.foreground_pid
                and last.conversation == conversation
                and now - last.at < REPEAT_SECONDS
            ):
                continue
            error = self.rozi.report(pane, conversation)
            if error is None:
                self.reported[pane.key] = Reported(pane.foreground_pid, conversation, now)
            else:
                log(f"pane {pane.pane_id}: {error}")
        # Only the session on screen is listed, so a pane missing from this poll may still be
        # running in another session. Forgetting it after a while costs one repeated report.
        self.reported = {
            key: last for key, last in self.reported.items() if now - last.at < 10 * REPEAT_SECONDS
        }


def poll_seconds() -> float:
    try:
        value = json.loads(os.environ.get("ROZI_EXTENSION_CONFIG") or "{}").get("poll_seconds")
    except (ValueError, AttributeError):
        value = None
    return float(value) if isinstance(value, (int, float)) and value > 0 else 2.0


def main() -> int:
    rozi = Rozi()
    if not rozi.supports_session_reports():
        log(f"this host's rozi cannot name a pane's conversation ({CAPABILITY}); update rozi")
        return 0
    watcher = Watcher(rozi, Processes())
    interval = poll_seconds()
    while True:
        watcher.poll()
        time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main())
