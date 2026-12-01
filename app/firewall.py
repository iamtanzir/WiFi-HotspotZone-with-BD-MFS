"""Applies per-device firewall state through the root-owned helper scripts."""
from __future__ import annotations

import os
import subprocess
from typing import Protocol


class FirewallError(RuntimeError):
    pass


class Firewall(Protocol):
    def grant(self, mac: str) -> None: ...

    def revoke(self, mac: str) -> None: ...


class ScriptFirewall:
    """Runs grant-mac.sh / revoke-mac.sh, through 'sudo -n' when not already root."""

    def __init__(self, grant_script: str, revoke_script: str, timeout: float = 20.0) -> None:
        self._grant = grant_script
        self._revoke = revoke_script
        self._timeout = timeout

    def _run(self, script: str, mac: str) -> None:
        cmd = [script, mac]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n", *cmd]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self._timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise FirewallError(f"{script} could not run: {exc}") from exc
        if proc.returncode != 0:
            raise FirewallError(f"{script} exited {proc.returncode}: {proc.stderr.strip()}")

    def grant(self, mac: str) -> None:
        self._run(self._grant, mac)

    def revoke(self, mac: str) -> None:
        self._run(self._revoke, mac)
