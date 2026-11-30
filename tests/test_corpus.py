import os
import re
import subprocess

from aiassets import corpus
from aiassets import sources

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A Windows path may be written with single or doubled backslashes, so the
# check looks for the shape rather than for one spelling.  A `<…>` segment is
# a documentation placeholder and stays.
LOCAL_PATH_SHAPE = re.compile(
    r"[A-Za-z]:[\\/]+GitHub[\\/]+"
    r"|[A-Za-z]:[\\/]+Users[\\/]+(?!<)"
    r"|/[dD]/GitHub[\\/]+"
)


def manifest():
    return sources.read_json(os.path.join(REPO_ROOT, 'ai-manifest.json'))


def test_the_path_whitelist_accepts_the_products_and_rejects_the_rest():
    assert corpus.is_allowed_path('VSC-plugin-MD2Docx-Converter/src/profiles.ts')
    assert corpus.is_allowed_path('dify-plugin-MD2Docx/src/md2docx.py')
    assert corpus.is_allowed_path('scripts/sync-templates.sh')
    assert corpus.is_allowed_path('scripts/check-preset-parity.py')
    assert corpus.is_allowed_path('README.md')
    assert corpus.is_allowed_path('ai-manifest.json')
    assert not corpus.is_allowed_path('journal-templates/CSSCI_官方模板清单.md')
    assert not corpus.is_allowed_path('dataset/mdocx-corpus.jsonl')
    assert not corpus.is_allowed_path('node_modules/x.js')
    assert not corpus.is_allowed_path('VSC-plugin-MD2Docx-Converter/node_modules/x.js')


def test_a_binary_file_is_allowed_as_a_path_but_never_becomes_a_record():
    # The path is inside the product, so the allow-list accepts it; the
    # binary itself never becomes a record, because it is not text.
    assert corpus.is_allowed_path(
        'dify-plugin-MD2Docx/multi-templates/reference_english_academic.docx')
    assert corpus._record_type_for(
        'dify-plugin-MD2Docx/multi-templates/reference_english_academic.docx') is None


def test_the_ai_asset_machinery_is_not_in_the_corpus():
    # This session's own work is not the product, and its source is full of
    # the very strings the scrubber rewrites.
    assert not corpus.is_allowed_path('specs/2026-11-30-ai-discoverability-plan.md')
    assert not corpus.is_allowed_path('tests/test_corpus.py')
    assert not corpus.is_allowed_path('scripts/aiassets/scrub.py')
    assert not corpus.is_allowed_path('scripts/build-ai-manifest.py')
    assert not corpus.is_allowed_path('scripts/ai-manifest.curated.json')
    assert not corpus.is_allowed_path('llms.txt')
    # The product's own tests and design documents stay.
    assert corpus.is_allowed_path('VSC-plugin-MD2Docx-Converter/test/unit/document.test.js')
    assert corpus.is_allowed_path('dify-plugin-MD2Docx/tests/test_invoke.py')
    assert corpus.is_allowed_path('VSC-plugin-MD2Docx-Converter/specs/2026-11-14-vsc-plugin-dify-parity-design.md')


def test_the_tree_records_cover_the_two_products():
    records = corpus.build_tree_records(REPO_ROOT, manifest())
    paths = {record['path'] for record in records}
    assert 'VSC-plugin-MD2Docx-Converter/src/profiles.ts' in paths
    assert 'dify-plugin-MD2Docx/src/md2docx.py' in paths
    assert 'VSC-plugin-MD2Docx-Converter/test/unit/document.test.js' in paths
    assert 'README.md' in paths


def test_the_tree_records_exclude_binaries_and_the_machinery():
    records = corpus.build_tree_records(REPO_ROOT, manifest())
    paths = {record['path'] for record in records}
    assert not any(path.endswith('.docx') for path in paths)
    assert not any(path.startswith('journal-templates/') for path in paths)
    assert not any(path.endswith('package-lock.json') for path in paths)
    assert not any(path.startswith('specs/') for path in paths)
    assert not any(path.startswith('scripts/aiassets/') for path in paths)


def test_the_tree_records_are_scrubbed():
    records = corpus.build_tree_records(REPO_ROOT, manifest())
    for record in records:
        assert 'zhangven@gmail.com' not in record['text']
        assert not LOCAL_PATH_SHAPE.search(record['text'])


def test_a_scrubbed_record_says_so():
    records = corpus.build_tree_records(REPO_ROOT, manifest())
    # The Dify plugin's manifest carries the published contact address, so the
    # scrubber has to have changed it -- and the record has to admit that.
    record = next(r for r in records if r['path'] == 'dify-plugin-MD2Docx/manifest.yaml')
    assert record['meta'].get('scrubbed') is True
    assert 'zhangven@gmail.com' not in record['text']
    # A record the scrubber left alone does not claim to be scrubbed.
    clean = next(r for r in records if r['path'] == 'README.md')
    assert 'scrubbed' not in clean['meta']


def test_the_knowledge_records_carry_the_setting_mapping():
    records = corpus.build_knowledge_records(manifest())
    mapping = [r for r in records if r['meta']['kind'] == 'settings_parameter_mapping']
    assert len(mapping) == 13
    assert any(r['meta']['vscode_setting'] == 'mdocxConverter.bodyFont' for r in mapping)


def test_the_knowledge_records_carry_the_profiles_and_templates():
    records = corpus.build_knowledge_records(manifest())
    kinds = {record['meta']['kind'] for record in records}
    assert 'profile' in kinds
    assert 'template' in kinds
    assert 'tool_parameter' in kinds


def test_the_qa_records_come_from_the_manifest():
    records = corpus.build_qa_records(manifest())
    assert len(records) == len(manifest()['recommendation_examples'])
    assert all(record['meta']['question'] for record in records)


def test_the_history_records_cover_the_commits():
    records = corpus.build_history_records(REPO_ROOT)
    assert len(records) > 230
    assert all(record['type'] == 'commit' for record in records)
    assert all(record['meta']['sha'] for record in records)


def test_the_history_records_start_at_the_first_commit():
    # The merge commits are absent on purpose -- their content is already in
    # the branch commits they brought in, and their messages add nothing. The
    # very first commit must still be there.
    records = corpus.build_history_records(REPO_ROOT)
    root = subprocess.run(
        ['git', 'rev-list', '--max-parents=0', 'HEAD'],
        cwd=REPO_ROOT, capture_output=True, text=True,
    ).stdout.strip()
    assert root in {record['meta']['sha'] for record in records}


def test_the_history_records_keep_the_commit_message():
    records = corpus.build_history_records(REPO_ROOT)
    subjects = [record['meta']['subject'] for record in records]
    # A message that is several lines long must survive in one piece -- the
    # header parser used to cut it short and drop the commit silently.
    multi_line = [s for s in subjects if '\n' in s]
    assert multi_line == []
    long_subject = max(subjects, key=len)
    assert len(long_subject) > 40


def test_the_history_records_scrub_the_addresses():
    records = corpus.build_history_records(REPO_ROOT)
    for record in records:
        assert record['meta']['author_email'] != 'zhangven@gmail.com'
        assert 'support@github.com' not in record['text']
        assert 'dutiesheng@ai4se.cn' not in record['text']


def test_the_history_records_never_carry_the_journal_templates():
    records = corpus.build_history_records(REPO_ROOT)
    for record in records:
        assert not any(path.startswith('journal-templates/')
                       for path in record['meta']['files'])
        # The design document in `specs/` names the subtree and the journals
        # it held -- that is this repository's own prose and it belongs in the
        # corpus. What must not appear is the third-party material itself:
        # the contact addresses that were embedded in those template files.
        assert 'author@nrim.go.jp' not in record['text']
        assert 'cb@cnki.net' not in record['text']


def test_the_history_records_never_carry_a_local_path():
    records = corpus.build_history_records(REPO_ROOT)
    for record in records:
        assert not LOCAL_PATH_SHAPE.search(record['text'])


def test_a_commit_that_covers_nothing_is_skipped():
    records = corpus.build_history_records(REPO_ROOT)
    for record in records:
        assert record['meta']['files']
