"""ACE acceptance tests for `auto-blog` (`D:/autostack/auto-blog`).

Exercises the real `auto-ui-tool --internal-vm-exec-ace` package lane
(merged in-process backend, zero TCP):
- cold boot & initial in-process backend queries (`/api/user`, `/api/articles`, `/api/drafts`)
- navigation dispatches (`GoDemo`, `GoAuthor`)
- multi-instance state isolation and negative `AUTO_UI_ENGINE=vm` refusal
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ENTRY = REPO_ROOT / "src" / "front" / "app.at"
DEFAULT_TOOL = pathlib.Path(
    r"D:\autostack\plan-artifacts\plan-064\auto-os\build\debug\auto-ui-tool.exe"
)


def resolve_tool_bin() -> pathlib.Path:
    env_bin = os.environ.get("AUTO_UI_ACE_BIN") or os.environ.get("AUTO_UI_TOOL_BIN")
    if env_bin:
        p = pathlib.Path(env_bin)
        if not p.is_file():
            raise FileNotFoundError(f"AUTO_UI_TOOL_BIN not found: {p}")
        return p
    if DEFAULT_TOOL.is_file():
        return DEFAULT_TOOL
    raise FileNotFoundError(
        f"auto-ui-tool.exe not found at {DEFAULT_TOOL}; set AUTO_UI_TOOL_BIN"
    )


def package_states(ev: dict, instance: int = 0) -> dict:
    sessions = ev.get("sessions") or []
    if not sessions:
        raise AssertionError("evidence missing sessions")
    st = sessions[0].get("package_states") or sessions[0].get("states") or []
    if instance >= len(st):
        raise AssertionError(f"missing states[{instance}] (len={len(st)})")
    return dict(st[instance])


def dispatch_messages(ev: dict, instance: int = 0) -> list[str]:
    logs = ev.get("dispatch_log") or []
    return [
        entry.get("msg", "")
        for entry in logs
        if entry.get("instance") == instance
    ]


def run_ace_blog(
    *,
    script: str = "",
    hold_ms: int = 15000,
    min_frames: int = 4,
    tick_ms: int = 100,
    instances: int = 1,
    engine: str = "ace",
    expect_ok: bool = True,
) -> tuple[subprocess.CompletedProcess[str], dict | None]:
    tool = resolve_tool_bin()
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix="auto-blog-ace-"))
    ev_path = tmp_dir / "evidence.json"
    try:
        env = os.environ.copy()
        env["AUTO_UI_ENGINE"] = engine
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = str(min_frames)
        env["AUTO_UI_TICK_INTERVAL_MS"] = str(tick_ms)
        env["AUTO_UI_INSTANCES"] = str(instances)
        if script:
            env["AUTO_UI_SCRIPT"] = script
        else:
            env.pop("AUTO_UI_SCRIPT", None)

        res = subprocess.run(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if expect_ok and res.returncode != 0:
            raise AssertionError(
                f"auto-ui-tool failed (rc={res.returncode})\n"
                f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
            )
        ev = (
            json.loads(ev_path.read_text(encoding="utf-8"))
            if ev_path.is_file()
            else None
        )
        return res, ev
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


class AutoBlogAceAcceptanceTests(unittest.TestCase):
    def test_01_cold_boot_and_navigation(self) -> None:
        res, ev = run_ace_blog(
            script="1:send:0:GoDemo,2:send:0:GoAuthor",
            hold_ms=15000,
            min_frames=5,
            tick_ms=100,
        )
        self.assertIsNotNone(ev)
        combined = f"{res.stdout}\n{res.stderr}"
        self.assertIn("REQ GET /api/user", combined)
        self.assertIn("REQ GET /api/articles", combined)
        self.assertIn("REQ GET /api/drafts", combined)
        msgs = dispatch_messages(ev, 0)
        self.assertIn("GoDemo", msgs)
        self.assertIn("GoAuthor", msgs)
        s0 = package_states(ev, 0)
        self.assertIsInstance(s0, dict)

    def test_02_multi_instance_isolation(self) -> None:
        _, ev = run_ace_blog(
            script="1:send:1:GoDemo",
            hold_ms=15000,
            min_frames=4,
            tick_ms=100,
            instances=2,
        )
        self.assertIsNotNone(ev)
        self.assertNotIn("GoDemo", dispatch_messages(ev, 0))
        self.assertIn("GoDemo", dispatch_messages(ev, 1))
        s0 = package_states(ev, 0)
        s1 = package_states(ev, 1)
        self.assertIsInstance(s0, dict)
        self.assertIsInstance(s1, dict)

    def test_03_vm_engine_refusal(self) -> None:
        res, _ = run_ace_blog(
            hold_ms=2000,
            min_frames=2,
            engine="vm",
            expect_ok=False,
        )
        self.assertNotEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
