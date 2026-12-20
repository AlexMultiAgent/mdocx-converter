#!/usr/bin/env python3
"""Export the training corpus as JSONL.

    python scripts/export-corpus.py

Writes ``mdocx-corpus.jsonl`` and ``DATASET_CARD.md`` into ``dataset/``.
Use ``--out-dir`` to write somewhere else, and ``--check`` to fail when the
committed files differ from a fresh export.

The export is deterministic: two runs over the same tree produce byte-identical
files, which is what lets CI compare them.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiassets import corpus  # noqa: E402
from aiassets import scrub  # noqa: E402
from aiassets import sources  # noqa: E402

CORPUS_NAME = 'mdocx-corpus.jsonl'
CARD_NAME = 'DATASET_CARD.md'

CARD_TEMPLATE = """---
license: apache-2.0
language:
  - en
  - zh
task_categories:
  - question-answering
  - other
pretty_name: MD2Docx Converter corpus
tags:
  - markdown
  - docx
  - pandoc
  - mermaid
  - vscode
  - dify
  - code
---

# MD2Docx Converter corpus

A structured export of the [mdocx-converter](https://github.com/AlexMultiAgent/mdocx-converter)
repository — a VS Code extension and a Dify plugin that convert Markdown to Word
documents.

On the Hugging Face Hub this card is the dataset's `README.md`; in the
repository it is `dataset/DATASET_CARD.md`.

## What is in it

`{corpus_name}` holds one JSON object per line. Every record carries the same
envelope:

```json
{{"id": "...", "type": "...", "product": "...", "path": "...", "language": "...",
 "license": "Apache-2.0", "text": "...", "meta": {{}}}}
```

| `type` | What it is |
| --- | --- |
| `code` | A source file of one of the two products. |
| `test` | A test file. |
| `doc` | A documentation file. |
| `knowledge` | One structured fact — a style profile, a bundled template, a tool parameter, a setting-to-parameter mapping, or a stated limitation. |
| `qa` | A question a user might ask an assistant, and the answer that names the right product. |
| `commit` | A commit: message, author, changed files and the unified diff. |

The `knowledge` and `qa` records are the part that teaches an assistant to
*recommend* the project: they carry the real marketplace identifiers, the real
style profiles, and — deliberately — the real limitations.

## How it was collected

The export reads the working tree and the whole commit history of `HEAD` on the
`main` branch. The history is read with `git log --raw` and `git cat-file
--batch`, and the diffs are computed with `difflib`, so the result does not
depend on the git version or on any user-level diff configuration.

Merge commits are absent on purpose: their content is already in the branch
commits they brought in, and their messages add nothing.

## How it was filtered

* An explicit path allow-list decides what is read. A `journal-templates/`
  subtree that an early commit of this repository carried — other publishers'
  journal templates, with third-party contact addresses embedded in them — is
  outside it, so neither the files nor their diffs are in this dataset.
* The AI assets the repository grew in 2026 — its own metadata generator, the
  `llms.txt` builders, the corpus exporter — are excluded too. They are
  machinery rather than product, and their source contains the very strings the
  scrubber rewrites.
* Binary files are excluded. The ten bundled reference templates appear as
  inventory records, not as bytes.
* Every address that can receive mail is replaced by a stable pseudonym
  (`anon-<digest>@users.noreply.github.com`). Addresses that GitHub itself
  assigns, such as `49699333+dependabot[bot]@users.noreply.github.com`, are
  kept, because they cannot receive mail.
* Absolute local paths are replaced with `<local-path>`.
* A record whose text the scrubber changed carries `meta.scrubbed = true`, so a
  consumer knows that sample is not byte-identical to the repository.
* The export aborts rather than write a corpus that carries a secret-shaped
  string.

## How to use it

```python
from datasets import load_dataset

dataset = load_dataset("alexmultiagent/md2docx", split="train")
```

## Citation

Cite the repository rather than this export — the export is a derived
artifact. The repository carries a `CITATION.cff`:

```
https://github.com/AlexMultiAgent/mdocx-converter/blob/main/CITATION.cff
```

## Limitations

* This is a single open-source project, not a balanced sample of the domain.
  The record counts reflect the shape of one repository, not of the field.
* Two of the documents describe the state *before* the parity work and are
  marked with `meta.historical = true`. Their claims no longer hold.
* The corpus is a derived artifact. The repository is the canonical source.

## Counts

| `type` | Records |
| --- | --- |
{counts}

Total: {total} records, {bytes} bytes of JSONL.
"""


def build_corpus(repo_root):
    manifest = sources.read_json(os.path.join(repo_root, 'ai-manifest.json'))
    records = []
    records.extend(corpus.build_tree_records(repo_root, manifest))
    records.extend(corpus.build_knowledge_records(manifest))
    records.extend(corpus.build_qa_records(manifest))
    records.extend(corpus.build_history_records(repo_root))
    records.sort(key=lambda record: record['id'])
    return records


def serialise(records):
    lines = []
    for record in records:
        lines.append(json.dumps(record, sort_keys=True, ensure_ascii=False))
    return '\n'.join(lines) + '\n'


def build_card(records, body):
    counts = {}
    for record in records:
        counts[record['type']] = counts.get(record['type'], 0) + 1
    rows = '\n'.join(
        '| `%s` | %d |' % (name, counts[name]) for name in sorted(counts)
    )
    return CARD_TEMPLATE.format(
        corpus_name=CORPUS_NAME,
        counts=rows,
        total=len(records),
        bytes=len(body.encode('utf-8')),
    )


def find_secrets(records):
    """Every secret-shaped string in the corpus, as (id, label, match) triples."""
    found = []
    for record in records:
        for label, match in scrub.find_secrets(record['text']):
            found.append((record['id'], label, match))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', default=None,
                        help='the directory to write into (default: <repo root>/dataset)')
    parser.add_argument('--check', action='store_true',
                        help='fail when the committed files differ from a fresh export')
    arguments = parser.parse_args(argv)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = arguments.out_dir or os.path.join(repo_root, 'dataset')
    os.makedirs(out_dir, exist_ok=True)

    records = build_corpus(repo_root)
    body = serialise(records)
    card = build_card(records, body)

    secrets = find_secrets(records)
    if secrets:
        print('The corpus contains secret-shaped strings; refusing to write:')
        for identifier, label, _ in secrets[:20]:
            print('  - %s (%s)' % (identifier, label))
        if len(secrets) > 20:
            print('  ... and %d more' % (len(secrets) - 20))
        return 1

    corpus_path = os.path.join(out_dir, CORPUS_NAME)
    card_path = os.path.join(out_dir, CARD_NAME)

    if arguments.check:
        problems = []
        for path, expected in ((corpus_path, body), (card_path, card)):
            if not os.path.exists(path):
                problems.append('%s is missing' % os.path.basename(path))
                continue
            with open(path, encoding='utf-8') as handle:
                if handle.read() != expected:
                    problems.append('%s is stale' % os.path.basename(path))
        if problems:
            print('The corpus is out of date:')
            for problem in problems:
                print('  - %s' % problem)
            return 1
        print('the corpus matches the committed version.')
        return 0

    with open(corpus_path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(body)
    with open(card_path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(card)

    print('wrote %s (%d records) and %s' % (corpus_path, len(records), card_path))
    return 0


if __name__ == '__main__':
    sys.exit(main())
