"""Readers for the product sources the manifest is derived from.

Nothing here interprets the products; it only reads them.  The interpretation
lives in ``manifest.py``.
"""

import json
import os
import subprocess

import yaml

VSC_DIR = 'VSC-plugin-MD2Docx-Converter'
DIFY_DIR = 'dify-plugin-MD2Docx'

CURATED_FILE = os.path.join('scripts', 'ai-manifest.curated.json')


def read_text(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def read_json(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def read_yaml(path):
    with open(path, encoding='utf-8') as handle:
        return yaml.safe_load(handle)


def read_vsc_package(repo_root):
    return read_json(os.path.join(repo_root, VSC_DIR, 'package.json'))


def read_dify_manifest(repo_root):
    return read_yaml(os.path.join(repo_root, DIFY_DIR, 'manifest.yaml'))


def read_dify_tools(repo_root):
    """The three tool schemas, in a stable order."""
    tools_dir = os.path.join(repo_root, DIFY_DIR, 'tools')
    tools = []
    for name in sorted(os.listdir(tools_dir)):
        if name.endswith('.yaml'):
            tools.append(read_yaml(os.path.join(tools_dir, name)))
    return tools


def read_curated(repo_root):
    return read_json(os.path.join(repo_root, CURATED_FILE))


def read_vsc_presets(repo_root):
    """The preset table and the template map.

    Read from the compiled output, so the VS Code side has to be compiled
    first (``npm run compile``) — the same requirement the preset parity gate
    has.  The output is fetched with ``git``-free node calls, never with
    ``git log -p``, which is broken on this repository (see the design doc).
    """
    script = (
        "const p=require('./%s/out/profiles.js');"
        "const t=require('./%s/out/templates.js');"
        "console.log(JSON.stringify({presets:p.PROFILE_PRESETS, map:t.BUNDLED_REFERENCE_DOCX}))"
        % (VSC_DIR, VSC_DIR)
    )
    result = subprocess.run(
        ['node', '-e', script], capture_output=True, text=True, cwd=repo_root
    )
    if result.returncode != 0:
        raise RuntimeError(
            'the VS Code side is not compiled — run `npm run compile` in %s (%s)'
            % (VSC_DIR, result.stderr.strip())
        )
    return json.loads(result.stdout)
