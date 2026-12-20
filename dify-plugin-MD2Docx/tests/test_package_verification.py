from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "scripts" / "verify_package.py"
PACKAGER = ROOT / "scripts" / "package.py"
REQUIRED = (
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


def _write_package(path: Path, *, extra: str | None = None) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name in REQUIRED:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            archive.writestr(info, (ROOT / name).read_bytes())
        if extra is not None:
            archive.writestr(extra, "not part of the runtime package")


def _run_verifier(package: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VERIFIER), str(package), "--source-root", str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_repository_package_passes_verification(tmp_path):
    package = tmp_path / "MD2Docx.difypkg"
    built = subprocess.run(
        [sys.executable, str(PACKAGER), "--output", str(package)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert built.returncode == 0, built.stderr
    result = _run_verifier(package)

    assert result.returncode == 0, result.stderr
    assert "verified 31 runtime entries" in result.stdout


def test_package_verifier_accepts_a_complete_runtime_archive(tmp_path):
    package = tmp_path / "MD2Docx.difypkg"
    _write_package(package)

    result = _run_verifier(package)

    assert result.returncode == 0, result.stderr
    assert "verified" in result.stdout


@pytest.mark.parametrize(
    "extra", ["tests/test_secret.py", "CLAUDE.md", "scripts/package.py", "docs/notes.md"]
)
def test_package_verifier_rejects_development_files(tmp_path, extra):
    package = tmp_path / "MD2Docx.difypkg"
    _write_package(package, extra=extra)

    result = _run_verifier(package)

    assert result.returncode != 0
    assert "forbidden" in result.stderr.lower()


@pytest.mark.parametrize(
    "extra",
    [
        "tmp/scratch-notes.txt",
        ".vscode/settings.json",
        ".idea/workspace.xml",
        ".DS_Store",
        "Thumbs.db",
        "debug.err",
        "debug.out",
        ".gitattributes",
    ],
)
def test_package_verifier_rejects_local_scratch_and_editor_files(tmp_path, extra):
    package = tmp_path / "MD2Docx.difypkg"
    _write_package(package, extra=extra)

    result = _run_verifier(package)

    assert result.returncode != 0
    assert "forbidden" in result.stderr.lower()


@pytest.mark.parametrize("extra", ["notes.txt", "src/extra.py"])
def test_package_verifier_rejects_unexpected_extra_entries(tmp_path, extra):
    package = tmp_path / "MD2Docx.difypkg"
    _write_package(package, extra=extra)

    result = _run_verifier(package)

    assert result.returncode != 0
    assert "unexpected" in result.stderr.lower()


def test_package_verifier_rejects_a_packaged_file_that_differs_from_source(tmp_path):
    package = tmp_path / "MD2Docx.difypkg"
    with zipfile.ZipFile(package, "w") as archive:
        for name in REQUIRED:
            data = (ROOT / name).read_bytes()
            if name == "manifest.yaml":
                data = data + b"\n# local change\n"
            archive.writestr(name, data)

    result = _run_verifier(package)

    assert result.returncode != 0
    assert "differ from source" in result.stderr
