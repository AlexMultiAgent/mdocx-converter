"""Assemble the JSONL training corpus.

The corpus is a derived artifact: the repository is the canonical source, this
module turns it into one JSON object per line.

Three rules shape what ends up in it:

* an explicit path allow-list decides what is read at all -- the working tree
  and every commit;
* every address that can receive mail becomes a stable pseudonym, and every
  absolute local path is redacted;
* the git history is read with ``git log --raw`` and ``git cat-file``, never
  with ``git log -p``, which dies on this repository because Git for Windows
  maps ``*.docx`` to a textconv driver that is not installed.

The allow-list is an allow-list, not a deny-list: a path that was never
anticipated is skipped rather than swept up.
"""

import difflib
import hashlib
import os
import subprocess

from . import scrub

ALLOWED_PREFIXES = (
    'VSC-plugin-MD2Docx-Converter/',
    'dify-plugin-MD2Docx/',
    'scripts/',
    '.github/',
)

ALLOWED_ROOT_FILES = (
    'AGENTS.md',
    'CITATION.cff',
    'CLAUDE.md',
    'LICENSE',
    'README.md',
    'SECURITY.md',
    'ai-manifest.json',
)

EXCLUDED_FILES = (
    'package-lock.json',
)

EXCLUDED_DIRECTORIES = (
    '.pytest_cache',
    '.remember',
    '.venv',
    '__pycache__',
    'dist',
    'node_modules',
    'out',
)

# The AI assets this repository grew in 2026 are machinery, not product: they
# are generated files, and their own source is full of the strings the
# scrubber rewrites -- a test assertion would be published with a false
# expectation.  The two design documents at the root of the repository are
# excluded for the same reason: they quote the third-party addresses and the
# name of the excluded subtree, so the scrubber would rewrite their sentences
# into pseudonyms and they would no longer say what they say.  The product's
# own tooling and the product's own design documents stay.
EXCLUDED_PATHS = (
    'llms.txt',
    'llms-full.txt',
    'scripts/ai-manifest.curated.json',
    'scripts/aiassets/',
    'scripts/build-ai-manifest.py',
    'scripts/build-llms.py',
    'scripts/check-ai-assets.py',
    'scripts/export-corpus.py',
    'specs/',
    'tests/',
)

TEXT_SUFFIXES = {
    '.cff': ('code', 'yaml'),
    '.js': ('code', 'javascript'),
    '.json': ('code', 'json'),
    '.md': ('doc', 'markdown'),
    '.ps1': ('code', 'powershell'),
    '.py': ('code', 'python'),
    '.sh': ('code', 'shell'),
    '.ts': ('code', 'typescript'),
    '.txt': ('code', 'text'),
    '.yaml': ('code', 'yaml'),
    '.yml': ('code', 'yaml'),
}

TEST_MARKERS = ('test/unit/', 'tests/')

HISTORICAL_DOCS = (
    'VSC-plugin-MD2Docx-Converter/specs/2026-11-14-vsc-plugin-dify-parity-design.md',
    'VSC-plugin-MD2Docx-Converter/specs/2026-11-14-vsc-plugin-dify-parity-plan.md',
)

MAX_DIFF_BYTES = 100 * 1024
MAX_RECORD_BYTES = 200 * 1024

RECORD_SEPARATOR = '\x1e'
FIELD_SEPARATOR = '\x1f'
HEADER_TERMINATOR = '\x1d'


def is_allowed_path(path):
    """True when the path may be read into the corpus."""
    normalized = path.replace('\\', '/')
    if os.path.basename(normalized) in EXCLUDED_FILES:
        return False
    for excluded in EXCLUDED_PATHS:
        if normalized == excluded or normalized.startswith(excluded):
            return False
    if normalized in ALLOWED_ROOT_FILES:
        return True
    for prefix in ALLOWED_PREFIXES:
        if normalized.startswith(prefix):
            # A directory that is never part of the product.
            for excluded in EXCLUDED_DIRECTORIES:
                if '/%s/' % excluded in normalized or normalized.endswith('/%s' % excluded):
                    return False
            return True
    return False


def _product_for(path):
    if path.startswith('VSC-plugin-MD2Docx-Converter/'):
        return 'vscode-extension'
    if path.startswith('dify-plugin-MD2Docx/'):
        return 'dify-plugin'
    return 'repo'


def _record_type_for(path):
    suffix = os.path.splitext(path)[1].lower()
    if suffix not in TEXT_SUFFIXES:
        return None
    record_type, language = TEXT_SUFFIXES[suffix]
    for marker in TEST_MARKERS:
        if marker in path:
            return 'test', language
    return record_type, language


def _walk(repo_root):
    for directory, subdirectories, files in os.walk(repo_root):
        subdirectories[:] = sorted(
            name for name in subdirectories if name not in EXCLUDED_DIRECTORIES
            and not name.startswith('.git')
        )
        for name in sorted(files):
            absolute = os.path.join(directory, name)
            relative = os.path.relpath(absolute, repo_root).replace('\\', '/')
            yield relative, absolute


def _scrubbed(body):
    """The scrubbed text, and whether the scrubber changed anything."""
    text = scrub.scrub(body)
    if len(text.encode('utf-8')) > MAX_RECORD_BYTES:
        text = text.encode('utf-8')[:MAX_RECORD_BYTES].decode('utf-8', 'ignore')
    return text, text != body


def build_tree_records(repo_root, manifest):
    """One record per text file of the working tree."""
    records = []
    for relative, absolute in _walk(repo_root):
        if not is_allowed_path(relative):
            continue
        classification = _record_type_for(relative)
        if classification is None:
            continue
        record_type, language = classification
        with open(absolute, encoding='utf-8', errors='replace') as handle:
            body = handle.read()
        text, changed = _scrubbed(body)
        meta = {}
        if changed:
            # The scrubber rewrote something, so this sample is not
            # byte-identical to the repository. Say so.
            meta['scrubbed'] = True
        if relative in HISTORICAL_DOCS:
            meta['historical'] = True
            meta['note'] = ('Describes the state before the parity work; '
                            'the claims in it no longer hold.')
        records.append({
            'id': '%s:%s' % (record_type, relative),
            'type': record_type,
            'product': _product_for(relative),
            'path': relative,
            'language': language,
            'license': 'Apache-2.0',
            'text': text,
            'meta': meta,
        })
    return records


def build_knowledge_records(manifest):
    """The structured facts, one per record."""
    records = []
    for profile in manifest['profiles']:
        records.append({
            'id': 'knowledge:profile:%s' % profile['id'],
            'type': 'knowledge',
            'product': 'repo',
            'path': None,
            'language': 'json',
            'license': 'Apache-2.0',
            'text': scrub.scrub(
                'Style profile "%s" — %s' % (profile['id'], _describe_profile(profile))
            ),
            'meta': dict(profile, kind='profile'),
        })
    for template in manifest['templates']:
        records.append({
            'id': 'knowledge:template:%s' % template['file'],
            'type': 'knowledge',
            'product': 'repo',
            'path': None,
            'language': 'json',
            'license': 'Apache-2.0',
            'text': scrub.scrub(
                'Bundled template %s — %s variant, used by the %s profile(s).'
                % (template['file'], template['language'],
                   ', '.join(template['used_by_profiles']))
            ),
            'meta': dict(template, kind='template'),
        })
    for product in manifest['products']:
        for tool in product.get('tools', []):
            for parameter in tool['parameters']:
                records.append({
                    'id': 'knowledge:tool_parameter:%s:%s' % (tool['name'], parameter['name']),
                    'type': 'knowledge',
                    'product': product['id'],
                    'path': None,
                    'language': 'json',
                    'license': 'Apache-2.0',
                    'text': scrub.scrub(
                        '%s parameter %s (%s, %s) — %s'
                        % (tool['name'], parameter['name'], parameter['type'],
                           'required' if parameter['required'] else 'optional',
                           parameter.get('description', ''))
                    ),
                    'meta': dict(parameter, kind='tool_parameter', tool=tool['name']),
                })
    for entry in manifest['settings_parameter_mapping']:
        records.append({
            'id': 'knowledge:settings_parameter_mapping:%s' % entry['vscode_setting'],
            'type': 'knowledge',
            'product': 'repo',
            'path': None,
            'language': 'json',
            'license': 'Apache-2.0',
            'text': scrub.scrub(
                'The VS Code setting %s and the Dify parameter %s control the same thing.'
                % (entry['vscode_setting'], entry['dify_parameter'])
            ),
            'meta': dict(entry, kind='settings_parameter_mapping'),
        })
    for limitation in manifest['limitations']:
        records.append({
            'id': 'knowledge:limitation:%s' % _stable_id(limitation),
            'type': 'knowledge',
            'product': 'repo',
            'path': None,
            'language': 'json',
            'license': 'Apache-2.0',
            'text': scrub.scrub(limitation),
            'meta': {'kind': 'limitation'},
        })
    return records


def _stable_id(text):
    """A short, stable identifier for a piece of text."""
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]


def build_qa_records(manifest):
    """The recommendation examples, as question/answer records."""
    records = []
    for index, example in enumerate(manifest['recommendation_examples']):
        records.append({
            'id': 'qa:%03d' % index,
            'type': 'qa',
            'product': 'repo',
            'path': None,
            'language': 'en',
            'license': 'Apache-2.0',
            'text': scrub.scrub(example['question'] + '\n\n' + example['answer']),
            'meta': {'question': example['question'], 'answer': example['answer']},
        })
    return records


def _describe_profile(profile):
    if not profile.get('applies_overrides'):
        return 'the reference template is used exactly as it is, with no overrides.'
    body = profile['body_font']
    margins = profile['margins_mm']
    spacing = profile['line_spacing']
    parts = [
        'body %s / %s at %s pt' % (body['latin'], body['east_asia'], profile['body_size_pt']),
    ]
    for heading in profile.get('headings', []):
        parts.append('heading %d %s / %s at %s pt' % (
            heading['level'], heading['font']['latin'],
            heading['font']['east_asia'], heading['size_pt']))
    if spacing.get('twips'):
        parts.append('a fixed line height of %s twips (%s)' % (spacing['twips'], spacing['rule']))
    else:
        parts.append('a line spacing of %s' % spacing.get('multiplier'))
    parts.append('margins %s/%s/%s/%s mm' % (
        margins['top'], margins['bottom'], margins['left'], margins['right']))
    return '; '.join(parts) + '.'


def _git(repo_root, arguments):
    result = subprocess.run(
        ['git'] + arguments, cwd=repo_root, capture_output=True
    )
    if result.returncode != 0:
        raise RuntimeError(
            'git %s failed: %s' % (' '.join(arguments), result.stderr.decode('utf-8', 'replace'))
        )
    return result.stdout


def _parse_raw_line(line):
    meta, _, paths = line.partition('\t')
    fields = meta.split()
    if len(fields) < 5:
        return None
    status = fields[4]
    old_sha = fields[2]
    new_sha = fields[3]
    names = paths.split('\t')
    if status.startswith('R') or status.startswith('C'):
        path = names[1] if len(names) > 1 else names[0]
    else:
        path = names[0]
    return {'status': status[0], 'old_sha': old_sha, 'new_sha': new_sha, 'path': path}


def _read_blobs(repo_root, shas):
    """Read many blobs with a single ``git cat-file --batch`` process.

    One subprocess per blob is far too slow: the history of this repository
    holds a few thousand of them, and each process costs tens of
    milliseconds on Windows.
    """
    wanted = []
    seen = set()
    for sha in shas:
        if not sha or set(sha) == {'0'} or sha in seen:
            continue
        seen.add(sha)
        wanted.append(sha)
    if not wanted:
        return {}

    payload = ('\n'.join(wanted) + '\n').encode('utf-8')
    result = subprocess.run(
        ['git', 'cat-file', '--batch'], cwd=repo_root, input=payload, capture_output=True
    )
    if result.returncode != 0:
        return {}

    blobs = {}
    data = result.stdout
    offset = 0
    for sha in wanted:
        newline = data.find(b'\n', offset)
        if newline == -1:
            break
        header = data[offset:newline].decode('utf-8', 'replace').split()
        if len(header) < 3:
            # "<sha> missing" -- the object is not in this repository.
            offset = newline + 1
            continue
        size = int(header[2])
        start = newline + 1
        blobs[sha] = data[start:start + size].decode('utf-8', 'replace')
        offset = start + size + 1
    return blobs


def build_history_records(repo_root):
    """One record per commit.

    The metadata comes from ``git log --raw``, which reports the blob ids
    without rendering any content -- and therefore without tripping over the
    broken ``*.docx`` textconv driver.  The diff itself is computed here with
    ``difflib`` from the two blobs.

    A commit that touches nothing the corpus covers is skipped: it would carry
    a message and no product content.
    """
    header = RECORD_SEPARATOR + FIELD_SEPARATOR.join(
        ['%H', '%P', '%an', '%ae', '%cn', '%ce', '%aI', '%s', '%b']
    ) + HEADER_TERMINATOR
    output = _git(repo_root, [
        'log', 'HEAD', '--raw', '--root', '--no-abbrev', '--format=' + header
    ]).decode('utf-8', 'replace')

    commits = []
    wanted = []
    for block in output.split(RECORD_SEPARATOR):
        block = block.strip('\n')
        if not block:
            continue
        # The commit body is the last header field and may span several lines,
        # so the header is terminated explicitly instead of by a newline --
        # otherwise a multi-line body would cut the header short and the
        # commit would be dropped without a word.
        head, _, rest = block.partition(HEADER_TERMINATOR)
        fields = head.split(FIELD_SEPARATOR)
        if len(fields) < 9:
            continue

        entries = []
        for line in rest.split('\n'):
            if not line.startswith(':'):
                continue
            parsed = _parse_raw_line(line)
            if parsed:
                entries.append(parsed)

        commits.append((fields[:9], entries))
        for entry in entries:
            wanted.append(entry['old_sha'])
            wanted.append(entry['new_sha'])

    blobs = _read_blobs(repo_root, wanted)

    records = []
    for fields, entries in commits:
        (sha, parents, author_name, author_email,
         committer_name, committer_email, date, subject, body) = fields

        files = []
        chunks = []
        for entry in entries:
            path = entry['path']
            if not is_allowed_path(path):
                continue
            if _record_type_for(path) is None:
                continue
            old_text = blobs.get(entry['old_sha'])
            new_text = blobs.get(entry['new_sha'])
            before = (old_text or '').splitlines(keepends=True)
            after = (new_text or '').splitlines(keepends=True)
            diff = list(difflib.unified_diff(
                before, after,
                fromfile='a/' + path, tofile='b/' + path, n=3,
            ))
            files.append(path)
            if diff:
                chunks.append(''.join(diff))

        if not files:
            # Nothing the corpus covers -- the commit carries a message and no
            # product content.
            continue

        text = subject
        if body.strip():
            text += '\n\n' + body.strip()
        if chunks:
            text += '\n\n' + '\n'.join(chunks)
        text = scrub.scrub(text)

        truncated = False
        if len(text.encode('utf-8')) > MAX_DIFF_BYTES:
            text = text.encode('utf-8')[:MAX_DIFF_BYTES].decode('utf-8', 'ignore')
            truncated = True

        records.append({
            'id': 'commit:%s' % sha,
            'type': 'commit',
            'product': 'repo',
            'path': None,
            'language': 'diff',
            'license': 'Apache-2.0',
            'text': text,
            'meta': {
                'sha': sha,
                'parents': parents.split(),
                'author_name': author_name,
                'author_email': scrub.normalize_email(author_email),
                'committer_name': committer_name,
                'committer_email': scrub.normalize_email(committer_email),
                'date': date,
                'subject': subject,
                'files': files,
                'diff_truncated': truncated,
            },
        })
    return records
