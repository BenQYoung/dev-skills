"""在 macOS 当前登录账户下启停本机采集。停用保留已有经验和进度。"""

import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "local.codex.skill-evolution.collect"


def main():
    """只加载已安装脚本，拒绝覆盖未知任务或从源码临时目录运行。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "disable"))
    action = parser.parse_args().action
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    cli = home / "skills/skill-evolution/scripts/evolve.py"
    if (
        sys.platform != "darwin"
        or Path(__file__).resolve().parent != cli.parent
        or not cli.is_file()
    ):
        parser.error("请在 macOS 上从已安装的 Skill 运行")
    data = home / "skill-evolution-data"
    data.mkdir(mode=0o700, exist_ok=True)
    flag = data / "collection.enabled"
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    domain = "gui/" + str(os.getuid())
    job = domain + "/" + LABEL
    spec = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-B", "-E", "-s", str(cli), "collect"],
        "StartInterval": 3600,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "EnvironmentVariables": {
            "CODEX_HOME": str(home),
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        },
    }
    if plist.is_symlink() or (
        plist.exists() and plistlib.loads(plist.read_bytes()) != spec
    ):
        parser.error("已有不同配置，请先核对同名任务")
    loaded = (
        subprocess.run(
            ["/bin/launchctl", "print", job], check=False, capture_output=True
        ).returncode
        == 0
    )
    if loaded and not plist.exists():
        parser.error("同名任务已加载但来源未知")
    if action == "disable":
        flag.unlink(missing_ok=True)
        if loaded:
            subprocess.run(["/bin/launchctl", "bootout", job], check=True)
        plist.unlink(missing_ok=True)
        return
    plist.parent.mkdir(parents=True, exist_ok=True)
    if not plist.exists():
        with plist.open("xb") as output:
            plistlib.dump(spec, output)
    flag.touch(mode=0o600)
    if not loaded:
        subprocess.run(["/bin/launchctl", "bootstrap", domain, str(plist)], check=True)


if __name__ == "__main__":
    main()
