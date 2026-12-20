"""Static checks for operational shell scripts under scripts/."""
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
SCRIPTS = sorted(SCRIPTS_DIR.glob("*.sh"))


def test_all_shell_scripts_present():
    names = {p.name for p in SCRIPTS}
    expected = {
        "aws_checks.sh",
        "backup.sh",
        "check_ebs_mount.sh",
        "cleanup_checklist.sh",
        "deploy.sh",
        "e2e_check.sh",
        "mount_ebs.sh",
        "restore_snapshot.sh",
    }
    assert expected.issubset(names)


def test_shell_scripts_use_lf_line_endings():
    for path in SCRIPTS:
        raw = path.read_bytes()
        assert b"\r" not in raw, f"{path.name} contains CRLF (\\r\\n); Linux bash requires LF"
        assert raw.startswith(b"#!/usr/bin/env bash\n"), f"{path.name} missing bash shebang"


def test_aws_cli_scripts_use_valid_owner_ids_flag():
    for name in ("aws_checks.sh", "cleanup_checklist.sh"):
        text = (SCRIPTS_DIR / name).read_text(encoding="utf-8")
        assert "--owner-self" not in text
        assert "--owner-ids self" in text


def test_aws_checks_summary_avoids_indirect_expansion_bug():
    text = (SCRIPTS_DIR / "aws_checks.sh").read_text(encoding="utf-8")
    assert "${!services_seen[*]:-none}" not in text
