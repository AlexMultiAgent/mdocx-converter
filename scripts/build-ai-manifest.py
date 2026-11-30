#!/usr/bin/env python3
"""Generate ``ai-manifest.json`` from the product sources.

    cd VSC-plugin-MD2Docx-Converter && npm run compile && cd ..
    python scripts/build-ai-manifest.py

The VS Code side has to be compiled first, because the preset table is read
from ``out/profiles.js``.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiassets import manifest as manifest_module  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--out', default=None,
        help='the file to write (default: <repo root>/ai-manifest.json)',
    )
    arguments = parser.parse_args(argv)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_path = arguments.out or os.path.join(repo_root, 'ai-manifest.json')

    manifest = manifest_module.build_manifest(repo_root)
    with open(out_path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(manifest_module.serialise(manifest))

    print('wrote %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
