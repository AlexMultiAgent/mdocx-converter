import pytest

from aiassets import scrub


def test_github_noreply_addresses_are_kept():
    assert scrub.normalize_email('49699333+dependabot[bot]@users.noreply.github.com') == \
        '49699333+dependabot[bot]@users.noreply.github.com'
    assert scrub.normalize_email('alexmultiagent@users.noreply.github.com') == \
        'alexmultiagent@users.noreply.github.com'
    assert scrub.normalize_email('noreply@github.com') == 'noreply@github.com'


def test_real_addresses_become_stable_pseudonyms():
    first = scrub.normalize_email('zhangven@gmail.com')
    second = scrub.normalize_email('zhangven@gmail.com')
    assert first == second
    assert first.startswith('anon-')
    assert first.endswith('@users.noreply.github.com')
    assert 'gmail' not in first


def test_different_addresses_get_different_pseudonyms():
    assert scrub.normalize_email('a@example.com') != scrub.normalize_email('b@example.com')


def test_ssh_urls_are_not_treated_as_mailboxes():
    text = 'git clone --depth=1 git@github.com:langgenius/dify-marketplace-toolkit.git'
    assert scrub.scrub_emails(text) == text


def test_support_address_is_scrubbed():
    text = 'Signed-off-by: dependabot[bot] <support@github.com>'
    assert 'support@github.com' not in scrub.scrub_emails(text)


def test_local_paths_are_redacted():
    text = 'see `D:\\GitHub\\md-docx-mermaid-exporter\\journal-templates\\a.docx` for details'
    result = scrub.scrub_local_paths(text)
    assert '<local-path>' in result
    assert 'md-docx-mermaid-exporter' not in result


def test_git_bash_paths_are_redacted():
    assert 'mdocx-converter' not in scrub.scrub_local_paths('/d/GitHub/mdocx-converter/x.md')


def test_agent_directives_are_stripped():
    text = 'REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan.\n\n# Title\n'
    result = scrub.strip_agent_directives(text)
    assert 'REQUIRED SUB-SKILL' not in result
    assert '# Title' in result


def test_find_secrets_reports_nothing_for_clean_text():
    assert scrub.find_secrets('nothing to see here') == []


@pytest.mark.parametrize('sample', [
    'ghp_abcdefghijklmnopqrstuvwxyz0123',
    'github_pat_11ABCDEFG0abcdefghijklmnop',
    'xoxb-1234567890-abcdefghijkl',
    'AKIAIOSFODNN7EXAMPLE',
    '-----BEGIN RSA PRIVATE KEY-----',
])
def test_find_secrets_reports_token_shapes(sample):
    assert scrub.find_secrets(sample)


def test_scrub_applies_every_rule():
    text = 'mail zhangven@gmail.com at D:\\GitHub\\x\\y.md\nREQUIRED SKILL: do it\n'
    result = scrub.scrub(text)
    assert 'zhangven@gmail.com' not in result
    assert 'D:\\GitHub' not in result
    assert 'REQUIRED SKILL' not in result
