import json
import os
import re
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO_ROOT, 'scripts')

# A Windows path may be written with single or doubled backslashes, so the
# check looks for the shape rather than for one spelling.  A `<…>` segment is
# a documentation placeholder and stays.  `(?![\\/])` keeps the separator run
# maximal, so the placeholder guard is applied to the right character.
LOCAL_PATH_SHAPE = re.compile(
    r"[A-Za-z]:[\\/]+GitHub[\\/]+(?![\\/])"
    r"|[A-Za-z]:[\\/]+Users[\\/]+(?![\\/])(?!<)"
    r"|/[dD]/GitHub[\\/]+(?![\\/])"
)


def run(*arguments):
    return subprocess.run(
        [sys.executable] + list(arguments),
        cwd=REPO_ROOT, capture_output=True, text=True,
    )


def export(target):
    result = run(os.path.join(SCRIPTS, 'export-corpus.py'), '--out-dir', str(target))
    assert result.returncode == 0, result.stdout + result.stderr
    return target


def test_the_corpus_is_byte_identical_between_two_runs(tmp_path):
    first = export(tmp_path / 'first')
    second = export(tmp_path / 'second')

    assert (first / 'mdocx-corpus.jsonl').read_bytes() == (second / 'mdocx-corpus.jsonl').read_bytes()
    assert (first / 'DATASET_CARD.md').read_bytes() == (second / 'DATASET_CARD.md').read_bytes()


def test_every_record_has_the_envelope(tmp_path):
    target = export(tmp_path / 'out')

    with open(target / 'mdocx-corpus.jsonl', encoding='utf-8') as handle:
        records = [json.loads(line) for line in handle if line.strip()]

    assert records
    identifiers = [record['id'] for record in records]
    assert len(identifiers) == len(set(identifiers))
    for record in records:
        for key in ('id', 'type', 'product', 'license', 'text', 'meta'):
            assert key in record


def test_the_corpus_carries_no_real_address(tmp_path):
    target = export(tmp_path / 'out')

    body = (target / 'mdocx-corpus.jsonl').read_text(encoding='utf-8')
    assert 'zhangven@gmail.com' not in body
    assert 'support@github.com' not in body
    assert 'author@nrim.go.jp' not in body
    assert 'cb@cnki.net' not in body
    assert 'dutiesheng@ai4se.cn' not in body

    # The paths are checked on the decoded text: in the raw file the
    # backslashes are JSON-escaped, and the shape of a path is what matters.
    with open(target / 'mdocx-corpus.jsonl', encoding='utf-8') as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    for record in records:
        assert not LOCAL_PATH_SHAPE.search(record['text']), record['id']


def test_the_corpus_carries_no_third_party_material(tmp_path):
    target = export(tmp_path / 'out')

    # The repository's own prose may name the subtree that held the journal
    # templates of other publishers -- its own early README called them
    # "CSCI and CSSCI reference templates", and that is this repository's own
    # text. What must not be published is the material itself: the tables of
    # journal names, the official template pages and the contact addresses.
    body = (target / 'mdocx-corpus.jsonl').read_text(encoding='utf-8')
    for marker in ('cbpt.cnki.net',
                   'xtglxb.sjtu.edu.cn',
                   'xuebao.neu.edu.cn',
                   '期刊官方模板',
                   '系统管理学报',
                   '江汉论坛'):
        assert marker not in body, marker

    with open(target / 'mdocx-corpus.jsonl', encoding='utf-8') as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    for record in records:
        assert not (record['path'] or '').startswith('journal-templates/')
        for path in record['meta'].get('files', []):
            assert not path.startswith('journal-templates/')


def test_the_dataset_card_counts_the_records_it_describes(tmp_path):
    target = export(tmp_path / 'out')

    card = (target / 'DATASET_CARD.md').read_text(encoding='utf-8')
    with open(target / 'mdocx-corpus.jsonl', encoding='utf-8') as handle:
        records = [json.loads(line) for line in handle if line.strip()]

    counts = {}
    for record in records:
        counts[record['type']] = counts.get(record['type'], 0) + 1
    for name, count in counts.items():
        assert '| `%s` | %d |' % (name, count) in card
    assert 'Total: %d records' % len(records) in card
    assert 'alexmultiagent/md2docx' in card


def test_the_check_mode_fails_on_a_stale_corpus(tmp_path):
    target = export(tmp_path / 'out')
    corpus_path = target / 'mdocx-corpus.jsonl'
    corpus_path.write_text('{"id": "nonsense"}\n', encoding='utf-8')

    result = run(os.path.join(SCRIPTS, 'export-corpus.py'), '--out-dir', str(target), '--check')
    assert result.returncode == 1
    assert 'stale' in result.stdout


def test_the_check_mode_passes_on_a_fresh_corpus(tmp_path):
    target = export(tmp_path / 'out')

    result = run(os.path.join(SCRIPTS, 'export-corpus.py'), '--out-dir', str(target), '--check')
    assert result.returncode == 0, result.stdout + result.stderr
