"""Runs the root helper scripts against a fake iptables/ipset/sysctl to check arguments and rule order."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

# These are Linux shell scripts: bash plus util-linux flock. Windows and macOS dev boxes skip them
# instead of failing, while CI and the Raspberry Pi still run the full set.
_BASH = shutil.which("bash")
HAS_LINUX_SHELL = bool(_BASH) and subprocess.run(
    [_BASH, "-c", "command -v flock"], capture_output=True, check=False
).returncode == 0
pytestmark = pytest.mark.skipif(not HAS_LINUX_SHELL, reason="needs bash and flock from util-linux")
FAKE_TOOL = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
case " $* " in *" -C "*) exit "${FAKE_CHECK_RC:-1}" ;; esac
exit 0
"""


@pytest.fixture()
def sandbox(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("iptables", "ipset", "sysctl"):
        tool = bindir / name
        tool.write_text(FAKE_TOOL)
        tool.chmod(0o755)
    env_file = tmp_path / "hotspot.env"
    env_file.write_text("LAN_IFACE=wlan0\nWAN_IFACE=eth_wan\nPORTAL_IP=192.168.99.1\nPORTAL_PORT=8080\n")
    log = tmp_path / "calls.log"
    env = {
        "PATH": os.environ["PATH"],
        "HOTSPOT_IPTABLES": str(bindir / "iptables"),
        "HOTSPOT_IPSET": str(bindir / "ipset"),
        "HOTSPOT_SYSCTL": str(bindir / "sysctl"),
        "HOTSPOT_ENV_FILE": str(env_file),
        "HOTSPOT_LOCK": str(tmp_path / "lock"),
        "FAKE_LOG": str(log),
    }
    return env, log


def run(script, args, env, **extra):
    return subprocess.run(["bash", str(SCRIPTS / script), *args],
                          env={**env, **extra}, capture_output=True, text=True, check=False)


def test_grant_adds_return_rule_above_captive_catchall_and_forward_accept(sandbox):
    env, log = sandbox
    result = run("grant-mac.sh", ["AA:BB:CC:DD:EE:01"], env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text().splitlines()
    assert "-w -t nat -I HOTSPOT_CAPTIVE 1 -m mac --mac-source aa:bb:cc:dd:ee:01 -j RETURN" in lines
    assert "-w -I HOTSPOT_FWD 1 -m mac --mac-source aa:bb:cc:dd:ee:01 -j ACCEPT" in lines


def test_grant_is_idempotent_when_rules_already_exist(sandbox):
    env, log = sandbox
    assert run("grant-mac.sh", ["aa:bb:cc:dd:ee:01"], env, FAKE_CHECK_RC="0").returncode == 0
    assert not any(" -I " in line for line in log.read_text().splitlines())


@pytest.mark.parametrize("bad", ["aa:bb:cc:dd:ee", "zz:zz:zz:zz:zz:zz", "00:00:00:00:00:00",
                                 "01:00:5e:00:00:01", "aa:bb:cc:dd:ee:01; rm -rf /"])
def test_grant_rejects_bad_mac_before_touching_firewall(sandbox, bad):
    env, log = sandbox
    assert run("grant-mac.sh", [bad], env).returncode == 2
    assert not log.exists()


def test_revoke_removes_rules_with_a_bounded_loop(sandbox):
    env, log = sandbox
    result = run("revoke-mac.sh", ["aa:bb:cc:dd:ee:01"], env, FAKE_CHECK_RC="0")
    assert result.returncode == 0, result.stderr
    deletes = [line for line in log.read_text().splitlines() if " -D " in line]
    assert len(deletes) == 40  # 20 per rule: never loops forever, even if the check keeps succeeding


def test_revoke_without_rules_is_a_no_op(sandbox):
    env, log = sandbox
    assert run("revoke-mac.sh", ["aa:bb:cc:dd:ee:01"], env).returncode == 0
    assert not any(" -D " in line for line in log.read_text().splitlines())


def test_revoke_rejects_bad_mac(sandbox):
    env, _ = sandbox
    assert run("revoke-mac.sh", ["not-a-mac"], env).returncode == 2


def test_firewall_rebuild_sets_default_deny_captive_redirect_and_walled_garden(sandbox):
    env, log = sandbox
    result = run("firewall.sh", [], env)
    assert result.returncode == 0, result.stderr
    text = log.read_text()
    assert "-P FORWARD DROP" in text
    assert "-t nat -A PREROUTING -i wlan0 -p tcp --dport 80 -j HOTSPOT_CAPTIVE" in text
    assert "-A HOTSPOT_CAPTIVE -p tcp -j DNAT --to-destination 192.168.99.1:8080" in text
    assert "-A FORWARD -i wlan0 -m set --match-set hotspot_walled dst -j ACCEPT" in text
    assert "-A INPUT -i wlan0 -j DROP" in text
