#!/usr/bin/env python3
"""Generate ``llms.txt`` and ``llms-full.txt`` from ``ai-manifest.json``.

    python scripts/build-llms.py

Both files are written next to ``ai-manifest.json`` unless ``--out-dir``
says otherwise.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiassets import llms  # noqa: E402
from aiassets import sources  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', default=None,
                        help='the directory to write into (default: the repo root)')
    arguments = parser.parse_args(argv)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = arguments.out_dir or repo_root

    manifest = sources.read_json(os.path.join(repo_root, 'ai-manifest.json'))

    with open(os.path.join(out_dir, 'llms.txt'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(llms.build_llms_txt(manifest))
    with open(os.path.join(out_dir, 'llms-full.txt'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(llms.build_llms_full(manifest, repo_root))

    print('wrote %s and %s' % (os.path.join(out_dir, 'llms.txt'),
                               os.path.join(out_dir, 'llms-full.txt')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
