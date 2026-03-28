from enum import Enum
from pathlib import Path

import yaml

DEFAULT_WHITELIST = {
    "python",
    "python3",
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "find",
    "echo",
    "date",
    "pwd",
    "uname",
    "git",
    "which",
    "env",
    "printenv",
    "whoami",
    "file",
    "stat",
    "diff",
    "sort",
    "uniq",
    "tr",
    "cut",
    "seq",
    "tree",
    "realpath",
    "dirname",
    "basename",
}

DEFAULT_BLOCKLIST = {
    "rm",
    "rmdir",
    "sudo",
    "su",
    "chmod",
    "chown",
    "mkfs",
    "dd",
    "curl",
    "wget",
    "ssh",
    "nc",
    "ncat",
    "telnet",
    "kill",
    "killall",
    "shutdown",
    "reboot",
    "mount",
    "umount",
    "fdisk",
    "parted",
    "mkswap",
    "swapon",
    "swapoff",
    "iptables",
    "nft",
    "systemctl",
    "useradd",
    "userdel",
    "passwd",
    "chroot",
    "insmod",
    "rmmod",
    "modprobe",
}


class PolicyDecision(Enum):
    ALLOW = "allow"
    BLOCK = "block"
    ASK = "ask"


class ShellPolicy:
    def __init__(
        self,
        whitelist: set[str] | None = None,
        blocklist: set[str] | None = None,
    ):
        self.whitelist: set[str] = whitelist if whitelist is not None else set(DEFAULT_WHITELIST)
        self.blocklist: set[str] = blocklist if blocklist is not None else set(DEFAULT_BLOCKLIST)

    def check(self, command: list[str]) -> PolicyDecision:
        if not command:
            return PolicyDecision.BLOCK
        basename = Path(command[0]).name
        if basename in self.blocklist:
            return PolicyDecision.BLOCK
        if basename in self.whitelist:
            return PolicyDecision.ALLOW
        return PolicyDecision.ASK

    def add_to_whitelist(self, command_name: str) -> None:
        basename = Path(command_name).name
        if basename in self.blocklist:
            return  # Cannot whitelist a blocklisted command
        self.whitelist.add(basename)

    @classmethod
    def load(cls, path: Path) -> "ShellPolicy":
        whitelist = set(DEFAULT_WHITELIST)
        if path.exists():
            with open(path) as f:
                data = yaml.safe_load(f) or {}
            user_whitelist = data.get("whitelist", [])
            if isinstance(user_whitelist, list):
                whitelist |= set(user_whitelist)
        return cls(whitelist=whitelist, blocklist=set(DEFAULT_BLOCKLIST))

    def save(self, path: Path) -> None:
        data = {
            "whitelist": sorted(self.whitelist),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            f.write("# Shell commands approved by user. Auto-managed by local-skills.\n")
            yaml.safe_dump(data, f, default_flow_style=False)
