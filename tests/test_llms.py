import os
import re

from aiassets import llms
from aiassets import sources

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build():
    manifest = sources.read_json(os.path.join(REPO_ROOT, 'ai-manifest.json'))
    return llms.build_llms_txt(manifest), llms.build_llms_full(manifest, REPO_ROOT)


def test_llms_txt_has_the_required_shape():
    text, _ = build()
    assert text.startswith('# MD2Docx Converter\n')
    assert '> ' in text.split('\n')[2]
    assert '## Products' in text
    assert '## Tools' in text
    assert '## Docs' in text
    assert '## Datasets' in text


def test_llms_txt_links_the_two_marketplaces():
    text, _ = build()
    assert 'https://marketplace.visualstudio.com/items?itemName=alexmultiagent.mdocx-converter' in text
    assert 'https://marketplace.dify.ai/plugin/alexmultiagent/md2docx' in text


def test_llms_txt_links_raw_documents_not_html_pages():
    text, _ = build()
    for line in text.split('\n'):
        if 'raw.githubusercontent.com' in line:
            assert 'github.com/blob' not in line


def test_llms_txt_names_the_three_dify_tools():
    text, _ = build()
    for tool in ('md_to_docx', 'md_to_docx_advanced', 'mermaid_converter'):
        assert tool in text


def test_llms_full_contains_one_section_per_selected_document():
    _, full = build()
    headings = [line for line in full.split('\n') if line.startswith('## ')]
    assert len(headings) == len(llms.DOC_SOURCES)
    for title, _, _ in llms.DOC_SOURCES:
        assert '## %s' % title in full


def test_llms_full_excludes_the_spec_files():
    _, full = build()
    assert 'parity-plan' not in full
    assert 'parity-design' not in full


def test_llms_full_excludes_the_claude_files():
    _, full = build()
    # `CLAUDE.md` is mentioned by name in AGENTS.md, so the check is for the
    # content of those files, not for the string.
    assert '## CLAUDE.md' not in full
    assert 'Legacy config fallback' not in full


def test_llms_full_has_no_secret_or_local_path():
    _, full = build()
    assert 'D:\\GitHub' not in full
    assert 'zhangven@gmail.com' not in full
