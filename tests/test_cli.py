import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO_ROOT, 'scripts')


def run(*arguments):
    return subprocess.run(
        [sys.executable] + list(arguments),
        cwd=REPO_ROOT, capture_output=True, text=True,
    )


def test_check_ai_assets_passes_on_the_committed_tree():
    result = run(os.path.join(SCRIPTS, 'check-ai-assets.py'))
    assert result.returncode == 0, result.stdout + result.stderr


def test_build_ai_manifest_is_byte_stable(tmp_path):
    first = tmp_path / 'first.json'
    second = tmp_path / 'second.json'
    for target in (first, second):
        result = run(os.path.join(SCRIPTS, 'build-ai-manifest.py'), '--out', str(target))
        assert result.returncode == 0, result.stdout + result.stderr

    assert first.read_bytes() == second.read_bytes()


def test_the_committed_manifest_is_valid_json():
    with open(os.path.join(REPO_ROOT, 'ai-manifest.json'), encoding='utf-8') as handle:
        manifest = json.load(handle)
    assert manifest['schema_version'] == '1.0'
    assert len(manifest['products']) == 2


def test_the_llms_files_are_committed_and_name_the_products():
    for name in ('llms.txt', 'llms-full.txt'):
        path = os.path.join(REPO_ROOT, name)
        assert os.path.exists(path), '%s is missing' % name
        with open(path, encoding='utf-8') as handle:
            body = handle.read()
        assert 'MD2Docx' in body
