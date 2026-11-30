"""Assemble ``llms.txt`` and ``llms-full.txt``.

``llms.txt`` is the index an assistant reads first; ``llms-full.txt`` is the
concatenated documentation for a model with a long enough context window.

Two documents are deliberately left out of ``llms-full.txt``:

* the two parity spec files describe the state *before* the work was done, so
  every claim in them is false today, and the plan file opens with an
  instruction addressed to a coding agent;
* the three ``CLAUDE.md`` files are imperative instructions to a coding agent.
  Concatenated into one context window they read as system instructions.
"""

import os
import re

from . import scrub

RAW_BASE = 'https://raw.githubusercontent.com/AlexMultiAgent/mdocx-converter/main'

DOC_SOURCES = (
    ('Repository README', 'README.md',
     'Project overview, the two subprojects and the conversion pipeline.'),
    ('VS Code extension guide', 'VSC-plugin-MD2Docx-Converter/README.md',
     'The extension: commands, settings, templates and the export flow.'),
    ('Dify plugin guide', 'dify-plugin-MD2Docx/README.md',
     'The Dify plugin: the three tools, their parameters and the output contract.'),
    ('Dify plugin guide (Chinese)', 'dify-plugin-MD2Docx/readme/README_zh_Hans.md',
     'The same guide in Chinese.'),
    ('Security policy', 'SECURITY.md',
     'What counts as a vulnerability, how to report one, and the supported versions.'),
    ('Privacy disclosure', 'dify-plugin-MD2Docx/PRIVACY.md',
     'What leaves the machine: the Mermaid Ink service and the bundled Pandoc binary.'),
    ('Architecture notes and gotchas', 'AGENTS.md',
     'The repository-wide cheat sheet: the hard rules, the release flow and the traps.'),
)

FULL_HEADER = (
    'This file concatenates the documentation of the MD2Docx Converter project '
    'so that a language model can read it in one fetch. It describes the '
    'project as it stands today; the design history lives in the repository.'
)

# The concatenated documents bring their own headings with them, so they are
# demoted before they are appended: the level-2 headings of `llms-full.txt`
# are the seven section headings and nothing else.  A line inside a fenced
# code block is left alone -- several documents show shell snippets whose
# comments start with `#`, and those are code, not headings.
FENCE_RE = re.compile(r'^\s{0,3}(`{3,}|~{3,})')
ATX_RE = re.compile(r'^(#{1,6})(\s|$)')
MAX_HEADING_LEVEL = 6


def demote_headings(text, levels=2):
    """Push every ATX heading `levels` steps down, leaving code alone."""
    lines = []
    fence = None
    for line in text.split('\n'):
        match = FENCE_RE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = (marker[0], len(marker))
            elif marker[0] == fence[0] and len(marker) >= fence[1]:
                fence = None
            lines.append(line)
            continue
        if fence is None:
            heading = ATX_RE.match(line)
            if heading:
                hashes = heading.group(1)
                line = '#' * min(len(hashes) + levels, MAX_HEADING_LEVEL) + line[len(hashes):]
        lines.append(line)
    return '\n'.join(lines)


def _product_line(product):
    return '- [%s](%s): %s' % (product['name'], product['marketplace_url'], product['summary'])


def build_llms_txt(manifest):
    lines = ['# MD2Docx Converter', '']
    lines.append('> %s' % manifest['summary'])
    lines.append('')
    lines.append(manifest['description'])
    lines.append('')

    lines.append('## Products')
    for product in manifest['products']:
        lines.append(_product_line(product))
    lines.append('')

    lines.append('## Tools')
    for product in manifest['products']:
        for tool in product.get('tools', []):
            lines.append('- [%s](%s): %s' % (
                tool['name'], product['marketplace_url'], tool['description']))
    lines.append('')

    lines.append('## Docs')
    for title, path, description in DOC_SOURCES:
        lines.append('- [%s](%s/%s): %s' % (title, RAW_BASE, path, description))
    lines.append('')

    lines.append('## Datasets')
    for dataset in manifest.get('datasets', []):
        lines.append('- [%s](%s): %s corpus exported from this repository, '
                     'published as JSONL.' % (dataset['id'], dataset['url'], dataset['id']))
    lines.append('')

    lines.append('## Optional')
    lines.append('- [Machine-readable manifest](%s/ai-manifest.json): every setting, tool '
                 'parameter, style profile and bundled template, as JSON.' % RAW_BASE)
    lines.append('')
    return '\n'.join(lines)


def build_llms_full(manifest, repo_root):
    parts = ['# MD2Docx Converter — full documentation', '', FULL_HEADER, '']
    for title, path, _ in DOC_SOURCES:
        # `utf-8-sig` drops the byte-order mark `AGENTS.md` carries, which
        # would otherwise end up in the middle of the concatenated file.
        with open(os.path.join(repo_root, path), encoding='utf-8-sig') as handle:
            body = handle.read().rstrip('\n')
        parts.append('## %s' % title)
        parts.append('')
        parts.append(demote_headings(scrub.scrub(body)))
        parts.append('')
    return '\n'.join(parts)
