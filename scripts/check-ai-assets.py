#!/usr/bin/env python3
"""Regenerate every AI asset and compare it with the committed file.

    python scripts/check-ai-assets.py

The gate mirrors ``scripts/sync-templates.sh --check``: it rebuilds the
artifacts in a temporary directory and fails when the result differs from
what is committed.  ``--scope corpus`` adds the JSONL corpus, which depends
on the git history and therefore only runs where the history is complete.

The VS Code side has to be compiled first (``npm run compile`` in
``VSC-plugin-MD2Docx-Converter``), because the manifest is derived from the
compiled preset table.
"""

import argparse
import filecmp
import os
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO_ROOT, 'scripts')

ASSETS = ('ai-manifest.json', 'llms.txt', 'llms-full.txt')
CORPUS = ('mdocx-corpus.jsonl', 'DATASET_CARD.md')


def run(arguments):
    result = subprocess.run(
        [sys.executable] + arguments, cwd=REPO_ROOT, capture_output=True, text=True
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
    return result.returncode


def _compare(committed, rebuilt, name, problems):
    if not os.path.exists(committed):
        problems.append('%s is missing — run the build scripts' % name)
        return
    if not filecmp.cmp(committed, rebuilt, shallow=False):
        problems.append('%s is stale — run the build scripts' % name)


def check_assets():
    """The history-independent artifacts."""
    problems = []
    with tempfile.TemporaryDirectory() as temporary:
        if run([os.path.join(SCRIPTS, 'build-ai-manifest.py'),
                '--out', os.path.join(temporary, 'ai-manifest.json')]) != 0:
            return ['could not rebuild ai-manifest.json']
        if run([os.path.join(SCRIPTS, 'build-llms.py'), '--out-dir', temporary]) != 0:
            return ['could not rebuild llms.txt / llms-full.txt']
        for name in ASSETS:
            _compare(os.path.join(REPO_ROOT, name),
                     os.path.join(temporary, name), name, problems)
    return problems


def check_corpus():
    """The corpus, which depends on the git history."""
    problems = []
    with tempfile.TemporaryDirectory() as temporary:
        target = os.path.join(temporary, 'dataset')
        os.makedirs(target)
        if run([os.path.join(SCRIPTS, 'export-corpus.py'), '--out-dir', target]) != 0:
            return ['could not rebuild the corpus']
        for name in CORPUS:
            _compare(os.path.join(REPO_ROOT, 'dataset', name),
                     os.path.join(target, name), 'dataset/' + name, problems)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=('assets', 'all'), default='assets',
                        help='"assets" checks the manifest and the llms files; '
                             '"all" adds the corpus')
    arguments = parser.parse_args(argv)

    problems = check_assets()
    if arguments.scope == 'all':
        problems += check_corpus()

    if problems:
        print('AI asset drift detected:')
        for problem in problems:
            print('  - %s' % problem)
        return 1
    print('every AI asset matches the committed version.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
