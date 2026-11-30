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


def test_ssh_url_style_is_not_treated_as_mailboxes():
    text = 'git clone ssh://git@github.com/owner/repo.git'
    assert scrub.scrub_emails(text) == text


def test_ssh_url_style_with_a_port_is_not_treated_as_mailboxes():
    text = 'git clone ssh://git@ssh.github.com:443/owner/repo.git'
    assert scrub.scrub_emails(text) == text


def test_an_ssh_authority_without_a_path_is_not_treated_as_mailboxes():
    text = 'Push over `git@github.com:...`'
    assert scrub.scrub_emails(text) == text


def test_an_ssh_user_name_is_not_treated_as_mailboxes():
    text = 'git clone ssh://ssh@github.com/owner/repo.git'
    assert scrub.scrub_emails(text) == text


def test_an_address_inside_an_ssh_url_path_is_still_scrubbed():
    text = 'ssh://git@github.com/owner/zhangven@gmail.com'
    result = scrub.scrub_emails(text)
    assert result.startswith('ssh://git@github.com/owner/')
    assert 'zhangven@gmail.com' not in result


def test_an_address_inside_an_scp_remote_path_is_still_scrubbed():
    text = 'git@github.com:owner/zhangven@gmail.com'
    result = scrub.scrub_emails(text)
    assert result.startswith('git@github.com:owner/')
    assert 'zhangven@gmail.com' not in result


def test_a_mailbox_with_a_path_after_the_colon_is_still_scrubbed():
    text = 'real@mail.com:owner/repo'
    result = scrub.scrub_emails(text)
    assert 'real@mail.com' not in result
    assert result.endswith(':owner/repo')


def test_a_mailbox_with_a_port_after_the_colon_is_still_scrubbed():
    text = 'user@corp.com:8080/path'
    result = scrub.scrub_emails(text)
    assert 'user@corp.com' not in result
    assert result.endswith(':8080/path')


def test_git_as_a_mailbox_is_still_scrubbed():
    result = scrub.scrub_emails('write to git@gmail.com')
    assert 'git@gmail.com' not in result


def test_an_address_followed_by_a_colon_is_still_scrubbed():
    text = 'reach out to zhangven@gmail.com: it is hidden'
    result = scrub.scrub_emails(text)
    assert 'zhangven@gmail.com' not in result
    assert result.endswith(': it is hidden')


def test_an_address_followed_by_a_colon_and_a_digit_is_still_scrubbed():
    text = 'zhangven@gmail.com:5'
    result = scrub.scrub_emails(text)
    assert 'zhangven@gmail.com' not in result
    assert result.endswith(':5')


def test_an_address_inside_a_markdown_link_keeps_the_link():
    text = '[zhangven@gmail.com](mailto:zhangven@gmail.com)'
    result = scrub.scrub_emails(text)
    assert result.startswith('[anon-')
    assert '](mailto:anon-' in result
    assert result.endswith(')')


def test_one_address_maps_to_one_pseudonym_inside_a_markdown_link():
    text = '[zhangven@gmail.com](mailto:zhangven@gmail.com)'
    result = scrub.scrub_emails(text)
    pseudonyms = [part.split('@')[0] for part in result.split('anon-')[1:]]
    assert len(pseudonyms) == 2
    assert pseudonyms[0] == pseudonyms[1]


def test_the_bot_address_still_matches_as_one_address():
    text = 'Signed-off-by: dependabot[bot] <49699333+dependabot[bot]@users.noreply.github.com>'
    assert scrub.scrub_emails(text) == text


def test_support_address_is_scrubbed():
    text = 'Signed-off-by: dependabot[bot] <support@github.com>'
    assert 'support@github.com' not in scrub.scrub_emails(text)


def test_local_paths_are_redacted():
    text = 'see `D:\\GitHub\\md-docx-mermaid-exporter\\journal-templates\\a.docx` for details'
    result = scrub.scrub_local_paths(text)
    assert '<local-path>' in result
    assert 'md-docx-mermaid-exporter' not in result
    assert result == 'see `<local-path>` for details'


def test_a_placeholder_under_users_is_not_redacted():
    text = 'C:\\Users\\<UserName>\\AppData\\Local\\Temp\\mermaid-xxxxxx\\'
    assert scrub.scrub_local_paths(text) == text


def test_a_path_written_as_json_is_redacted():
    # A Windows path inside a JSON snippet carries doubled backslashes. A rule
    # that expects a single separator misses every such path, and the
    # maintainer's layout ships with it.
    text = '"paperifyMd.referenceDocx": "D:\\\\GitHub\\\\md-docx-mermaid-exporter\\\\journal-templates\\\\a.docx"'
    result = scrub.scrub_local_paths(text)
    assert 'md-docx-mermaid-exporter' not in result
    assert result == '"paperifyMd.referenceDocx": "<local-path>"'


def test_a_doubled_placeholder_under_users_is_not_redacted():
    text = 'C:\\\\Users\\\\<UserName>\\\\AppData'
    assert scrub.scrub_local_paths(text) == text


def test_a_placeholder_under_github_is_still_redacted():
    text = 'D:\\GitHub\\<something>'
    assert scrub.scrub_local_paths(text) == '<local-path>'


def test_a_local_path_stops_at_a_line_reference():
    text = 'see D:\\GitHub\\x\\y.md:12 for details'
    result = scrub.scrub_local_paths(text)
    assert result == 'see <local-path>:12 for details'


def test_git_bash_paths_are_redacted():
    assert 'mdocx-converter' not in scrub.scrub_local_paths('/d/GitHub/mdocx-converter/x.md')


def test_a_git_bash_path_keeps_the_rest_of_the_line():
    text = 'open /d/GitHub/mdocx-converter/x.md now'
    assert scrub.scrub_local_paths(text) == 'open <local-path> now'


def test_agent_directives_are_stripped():
    text = 'REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan.\n\n# Title\n'
    result = scrub.strip_agent_directives(text)
    assert 'REQUIRED SUB-SKILL' not in result
    assert '# Title' in result
    assert result == '\n# Title\n'


def test_a_stripped_directive_leaves_no_blank_line_behind():
    text = 'REQUIRED SKILL: do it\n# Title\n'
    assert scrub.strip_agent_directives(text) == '# Title\n'


def test_find_secrets_reports_nothing_for_clean_text():
    assert scrub.find_secrets('nothing to see here') == []


def test_find_secrets_ignores_a_word_that_ends_in_sk():
    assert scrub.find_secrets('task-abcdefghijklmnopqrst') == []


@pytest.mark.parametrize('sample', [
    'ghp_abcdefghijklmnopqrstuvwxyz0123',
    'github_pat_11ABCDEFG0abcdefghijklmnop',
    'xoxb-1234567890-abcdefghijkl',
    'AKIAIOSFODNN7EXAMPLE',
    'ASIAIOSFODNN7EXAMPLE',
    '-----BEGIN RSA PRIVATE KEY-----',
    '-----BEGIN PGP PRIVATE KEY BLOCK-----',
    'hf_' + 'a' * 34,
    'glpat-' + 'a' * 20,
    'dckr_pat_' + 'a' * 20,
    'npm_' + 'a' * 36,
])
def test_find_secrets_reports_token_shapes(sample):
    assert scrub.find_secrets(sample)


def test_find_secrets_reports_a_bare_api_key():
    assert scrub.find_secrets('sk-' + 'a' * 32)


def test_scrub_applies_every_rule():
    text = 'mail zhangven@gmail.com at D:\\GitHub\\x\\y.md\nREQUIRED SKILL: do it\n'
    result = scrub.scrub(text)
    assert 'zhangven@gmail.com' not in result
    assert 'D:\\GitHub' not in result
    assert 'REQUIRED SKILL' not in result


def test_scrub_is_idempotent():
    text = (
        'clone git@github.com:owner/repo.git or ssh://git@github.com/owner/repo.git\n'
        'mail zhangven@gmail.com at D:\\GitHub\\x\\y.md\n'
        'REQUIRED SKILL: do it\n'
        '[zhangven@gmail.com](mailto:zhangven@gmail.com)\n'
        'C:\\Users\\<UserName>\\AppData\\Local\\Temp\\mermaid-xxxxxx\\\n'
    )
    once = scrub.scrub(text)
    assert scrub.scrub(once) == once
