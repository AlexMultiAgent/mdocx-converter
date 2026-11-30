"""Scrubbing rules for everything this repository publishes.

Every string that leaves through ``llms.txt``, ``llms-full.txt`` or the JSONL
corpus passes through this module first.  The rules are deliberately narrow:
they remove what cannot be published and leave everything else alone.

The email rule has one branch and no per-address exception list.  An address
that GitHub itself assigns — one ending in ``@users.noreply.github.com``, or
exactly ``noreply@github.com`` — is kept, because it does not receive mail and
it is how GitHub attributes a commit to an account or an app.  Every other
address becomes ``anon-<digest>@users.noreply.github.com``: stable, so the same
address maps to the same pseudonym across every record; unable to receive
mail, so it reaches nobody; and free of a real local part, so it cannot be
mistaken for a GitHub account.

The digest is an unsalted SHA-256 of the address and it has to stay that way:
CI regenerates the corpus and compares the bytes, so a secret salt is not an
option.  The pseudonym therefore hides the address but does not make it
unguessable — anyone holding a candidate list can confirm a mapping by
hashing the candidates the same way.  What it guarantees is that the published
text carries no mailbox and no account that a reader could mistake for the
author.
"""

import hashlib
import re

GITHUB_NOREPLY_SUFFIX = '@users.noreply.github.com'
GITHUB_NOREPLY_EXACT = 'noreply@github.com'

# The local part starts with a word character, so a Markdown link keeps its
# bracket -- `[mail@example.com](mailto:mail@example.com)` -- while brackets
# are still allowed inside it, so the bot form `49699333+dependabot[bot]`
# matches as one address.
EMAIL_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._%+\-\[\]]*@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# SSH remotes look like mailboxes but are not.  They are matched before the
# email pass, stashed, and restored afterwards, so a documented clone command
# survives untouched.  The scp form requires a path after the colon, so that
# `someone@example.com: it is hidden` and `someone@example.com:5` are still
# treated as mailboxes.
SSH_URL_RE = re.compile(
    r"ssh://[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+(?::\d+)?/[^\s]*"
    r"|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+:(?=[^\s]*/)[^\s]*"
)

# Placeholder used while the SSH remotes are stashed.  It contains no `@`,
# so the email pass cannot match it.
SSH_PLACEHOLDER_RE = re.compile(r"\x00ssh-(\d+)\x00")

# A path under `Users\` whose next segment is a `<…>` placeholder is a
# documentation example, not the maintainer's layout, so it is left alone.
LOCAL_PATH_RE = re.compile(
    r"[A-Za-z]:[\\/](?:Users[\\/](?!<)|GitHub[\\/])[^\s\"'`,;)\]:]*"
    r"|/[dD]/GitHub/[^\s\"'`,;)\]:]*"
)

AGENT_DIRECTIVE_RE = re.compile(
    r"^[ \t]*REQUIRED (?:SUB-)?SKILL:.*$\n?", re.MULTILINE
)

SECRET_PATTERNS = (
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), 'GitHub personal access token'),
    (re.compile(r"gho_[A-Za-z0-9]{20,}"), 'GitHub OAuth token'),
    (re.compile(r"ghu_[A-Za-z0-9]{20,}"), 'GitHub user-to-server token'),
    (re.compile(r"ghs_[A-Za-z0-9]{20,}"), 'GitHub server-to-server token'),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), 'GitHub fine-grained token'),
    # The left boundary keeps `task-abcdefghijklmnopqrst` from reading as a key.
    (re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9]{16,}"), 'API key'),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), 'Slack token'),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), 'Google API key'),
    (re.compile(r"hf_[A-Za-z0-9]{20,}"), 'Hugging Face token'),
    (re.compile(r"glpat-[A-Za-z0-9_-]{20,}"), 'GitLab token'),
    (re.compile(r"dckr_pat_[A-Za-z0-9_-]{20,}"), 'Docker token'),
    (re.compile(r"npm_[A-Za-z0-9]{36}"), 'npm token'),
    (re.compile(r"(?:AKIA|ASIA|AROA|AIDA)[0-9A-Z]{16}"), 'AWS access key id'),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), 'private key'),
    (re.compile(r"-----BEGIN PGP PRIVATE KEY BLOCK-----"), 'PGP private key block'),
)


def is_github_identifier(address):
    """True for the addresses GitHub assigns; they cannot receive mail."""
    lowered = address.lower()
    return lowered.endswith(GITHUB_NOREPLY_SUFFIX) or lowered == GITHUB_NOREPLY_EXACT


def normalize_email(address):
    """Replace an address that can receive mail with a stable pseudonym."""
    if is_github_identifier(address):
        return address
    digest = hashlib.sha256(address.lower().encode('utf-8')).hexdigest()[:12]
    return 'anon-%s@users.noreply.github.com' % digest


def _replace_email(match):
    return normalize_email(match.group(0))


def scrub_emails(text):
    """Replace mailboxes with pseudonyms, leaving SSH remotes intact."""
    stashed = []

    def _stash(match):
        stashed.append(match.group(0))
        return '\x00ssh-%d\x00' % (len(stashed) - 1)

    def _restore(match):
        return stashed[int(match.group(1))]

    text = SSH_URL_RE.sub(_stash, text)
    text = EMAIL_RE.sub(_replace_email, text)
    return SSH_PLACEHOLDER_RE.sub(_restore, text)


def scrub_local_paths(text):
    return LOCAL_PATH_RE.sub('<local-path>', text)


def strip_agent_directives(text):
    return AGENT_DIRECTIVE_RE.sub('', text)


def find_secrets(text):
    """Every secret-shaped string in the text, as (label, match) pairs."""
    found = []
    for pattern, label in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            found.append((label, match.group(0)))
    return found


def scrub(text):
    """Apply every rule. This is the single entry point for the exporters."""
    return strip_agent_directives(scrub_local_paths(scrub_emails(text)))
