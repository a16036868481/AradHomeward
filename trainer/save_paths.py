"""One installation-relative home for player data and native server settings."""
from pathlib import Path


def save_directory(root):
    return Path(root).resolve() / 'saves'


def database_path(root):
    return save_directory(root) / 'dnf_a12.sqlite'


def legacy_database_path(root):
    return Path(root).resolve() / 'DNF60_ACT12/ACT12_Server/dnf_a12.sqlite'
