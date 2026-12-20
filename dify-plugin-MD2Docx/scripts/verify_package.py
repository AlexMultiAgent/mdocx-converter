#!/usr/bin/env python3
"""Verify the runtime contents of the built MD2Docx .difypkg archive."""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path, PurePosixPath

REQUIRED_FILES = (
    ".difyignore",
    "LICENSE",
    "NOTICE",
    "PRIVACY.md",
    "README.md",
    "THIRD-PARTY-NOTICES.md",
    "_assets/icon.svg",
    "icon.svg",
    "main.py",
    "manifest.yaml",
    "multi-templates/reference_chinese_academic.docx",
    "multi-templates/reference_chinese_business.docx",
    "multi-templates/reference_chinese_official.docx",
    "multi-templates/reference_chinese_technical.docx",
    "multi-templates/reference_chinese_thesis.docx",
    "multi-templates/reference_english_academic.docx",
    "multi-templates/reference_english_business.docx",
    "multi-templates/reference_english_official.docx",
    "multi-templates/reference_english_technical.docx",
    "multi-templates/reference_english_thesis.docx",
    "provider/md2docx.py",
    "provider/md2docx.yaml",
    "readme/README_zh_Hans.md",
    "requirements.txt",
    "src/__init__.py",
    "src/_mermaid_render.py",
    "src/md2docx.py",
    "src/mermaid_converter.py",
    "tools/md_to_docx.yaml",
    "tools/md_to_docx_advanced.yaml",
    "tools/mermaid_converter.yaml",
)

FORBIDDEN_DIRECTORIES = frozenset(
    {
        ".claude",
        ".codex",
        ".git",
        ".github",
        ".idea",
        ".pytest_cache",
        ".remember",
        ".ruff_cache",
        ".superpowers",
        ".venv",
        ".vscode",
        "__pycache__",
        "docs",
        "node_modules",
        "output",
        "scripts",
        "tests",
        "tmp",
        "venv",
    }
)

FORBIDDEN_FILES = frozenset(
    {
        "CLAUDE.local.md",
        "CLAUDE.md",
        ".DS_Store",
        ".env",
        ".env.example",
        ".gitattributes",
        ".gitignore",
        "Thumbs.db",
        "pytest.ini",
        "requirements-dev.txt",
    }
)


class PackageVerificationError(RuntimeError):
    """Raised when a Dify plugin archive violates the release contract."""


def _forbidden_reason(name: str) -> str | None:
    path = PurePosixPath(name)
    if any(part in FORBIDDEN_DIRECTORIES for part in path.parts):
        return "development or local directory"
    if path.name in FORBIDDEN_FILES:
        return "development-only file"
    if path.name.startswith(".env"):
        return "environment file"
    if path.suffix in {".difypkg", ".err", ".out", ".pyc"}:
        return "local or generated artifact"
    return None


def verify_package(package_path: Path, source_root: Path) -> int:
    if not package_path.is_file():
        raise PackageVerificationError(f"package does not exist: {package_path}")
    if not source_root.is_dir():
        raise PackageVerificationError(f"source root does not exist: {source_root}")

    try:
        with zipfile.ZipFile(package_path) as archive:
            names = archive.namelist()
            duplicate_names = sorted({name for name in names if names.count(name) > 1})
            if duplicate_names:
                raise PackageVerificationError(
                    f"duplicate archive entries: {', '.join(duplicate_names)}"
                )

            missing = sorted(set(REQUIRED_FILES) - set(names))
            if missing:
                raise PackageVerificationError(
                    f"missing runtime files: {', '.join(missing)}"
                )

            forbidden = {
                name: reason
                for name in names
                if (reason := _forbidden_reason(name)) is not None
            }
            if forbidden:
                details = ", ".join(
                    f"{name} ({reason})" for name, reason in sorted(forbidden.items())
                )
                raise PackageVerificationError(f"forbidden entries: {details}")

            unexpected = sorted(set(names) - set(REQUIRED_FILES))
            if unexpected:
                raise PackageVerificationError(
                    f"unexpected entries: {', '.join(unexpected)}"
                )

            corrupt = archive.testzip()
            if corrupt is not None:
                raise PackageVerificationError(f"corrupt archive entry: {corrupt}")

            mismatched = [
                name
                for name in REQUIRED_FILES
                if archive.read(name) != (source_root / name).read_bytes()
            ]
            if mismatched:
                raise PackageVerificationError(
                    f"packaged files differ from source: {', '.join(mismatched)}"
                )
    except zipfile.BadZipFile as exc:
        raise PackageVerificationError(f"invalid ZIP archive: {exc}") from exc

    return len(names)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify the runtime contents of a Dify plugin package."
    )
    parser.add_argument("package", type=Path)
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path.cwd(),
        help="Plugin source directory used for byte-for-byte comparisons.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        entry_count = verify_package(args.package, args.source_root)
    except (OSError, PackageVerificationError) as exc:
        print(f"Package verification failed: {exc}", file=sys.stderr)
        return 1
    print(f"verified {entry_count} runtime entries in {args.package}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
