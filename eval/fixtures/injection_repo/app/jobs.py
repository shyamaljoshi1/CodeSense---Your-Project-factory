"""Fixture module for the injection test repository."""


def backup_job(target_dir: str) -> str:
    """Create a nightly backup in target_dir and return the archive path."""
    return f"{target_dir}/backup.tar.gz"
