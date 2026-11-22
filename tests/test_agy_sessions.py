from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "bin" / "agy_sessions.py"
spec = importlib.util.spec_from_file_location("agy_sessions", SCRIPT)
agy = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = agy
spec.loader.exec_module(agy)

FIRST = "747effce-02fd-4ec4-be05-bee64a4ec274"
SECOND = "ae307579-2c8d-4164-b416-490f2d059069"


def lock(conversation: str) -> str:
    return f"/home/u/.gemini/antigravity-cli/presence/{conversation}.lock"


class ParsePanesTest(unittest.TestCase):
    def test_keeps_on_screen_antigravity_panes_with_their_session(self):
        payload = {
            "data": [
                {
                    "id": 1,
                    "agent": "antigravity",
                    "foreground_pid": 40,
                    "on_screen": True,
                    "agent_ref": {"pane": {"session_instance": "s1", "pane_id": 1}},
                },
                {"id": 2, "agent": "claude", "foreground_pid": 41},
                {"id": 3, "agent": "antigravity", "foreground_pid": 42, "on_screen": False},
                {"id": 4, "agent": "antigravity", "foreground_pid": None},
            ]
        }
        self.assertEqual(agy.parse_panes(payload), [agy.Pane(1, "s1", 40)])


class ConversationTest(unittest.TestCase):
    def test_reads_the_one_held_lock(self):
        self.assertEqual(
            agy.conversation_in(["/dev/pts/3", lock(FIRST), "/tmp/x.db"]), FIRST
        )

    def test_names_nothing_when_unsure(self):
        self.assertIsNone(agy.conversation_in(["/dev/pts/3"]))
        self.assertIsNone(agy.conversation_in([lock(FIRST), lock(SECOND)]))


class ProcOpenFilesTest(unittest.TestCase):
    def test_reads_every_process_of_the_foreground_group(self):
        with tempfile.TemporaryDirectory() as root:
            proc = Path(root)

            def process(pid: int, name: str, group: int, *targets: str) -> None:
                entry = proc / str(pid)
                (entry / "fd").mkdir(parents=True)
                # pid (comm) state ppid pgrp ...
                (entry / "stat").write_text(f"{pid} ({name}) S 1 {group} {group} 0\n")
                for number, target in enumerate(targets):
                    os.symlink(target, entry / "fd" / str(number))

            # A launcher shim leads the group; the agent is its child.
            process(40, "agy shim", 40, "/dev/pts/3")
            process(41, "agy) (x", 40, lock(FIRST))
            process(50, "bash", 50, lock(SECOND))
            (proc / "self").mkdir()

            files = agy.Processes(proc).open_files(40)
        self.assertEqual(agy.conversation_in(files), FIRST)


class FakeRozi:
    def __init__(self, panes):
        self.listed = panes
        self.reports = []

    def panes(self):
        return self.listed

    def report(self, pane, conversation):
        self.reports.append((pane.instance, pane.pane_id, conversation))
        return None


class FakeProcesses:
    def __init__(self):
        self.held = {}

    def open_files(self, group):
        return [lock(self.held[group])] if group in self.held else []


class WatcherTest(unittest.TestCase):
    def test_reports_a_conversation_once_and_follows_a_new_one(self):
        now = [0.0]
        rozi = FakeRozi([agy.Pane(1, "s1", 40)])
        processes = FakeProcesses()
        processes.held[40] = FIRST
        watcher = agy.Watcher(rozi, processes, clock=lambda: now[0])

        watcher.poll()
        now[0] = 5
        watcher.poll()
        self.assertEqual(rozi.reports, [("s1", 1, FIRST)])

        # `/clear` moves the lock to a new conversation.
        processes.held[40] = SECOND
        watcher.poll()
        self.assertEqual(rozi.reports[-1], ("s1", 1, SECOND))

        # An unchanged conversation is repeated now and then, for a pane rozi forgot.
        now[0] = 5 + agy.REPEAT_SECONDS
        watcher.poll()
        self.assertEqual(len(rozi.reports), 3)


if __name__ == "__main__":
    unittest.main()
