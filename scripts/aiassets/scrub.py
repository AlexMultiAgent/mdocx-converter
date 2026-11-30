"""Scrubbing rules for everything this repository publishes.

Every string that leaves through ``llms.txt``, ``llms-full.txt`` or the JSONL
corpus passes through this module first.  The rules are deliberately narrow:
they remove what cannot be published and leave everything else alone.

The email rule has one branch and no per-address exception list.  An address
that GitHub itself assigns — one ending in ``@users.noreply.github.com``, or
exactly ``noreply@github.com`` — is kept, because it does not receive mail and
it is how GitHub attributes a commit to an account or an app.  Every other
address becomes ``anon-<digest>@users.noreply.github.com``: stable, so the same
address maps to the same pseudonym across every record; unresolvable, so it
reaches nobody; and free of a real local part, so it cannot be mistaken for a
GitHub account.
"""

import hashlib
import re

GITHUB_NOREPLY_SUFFIX = '@users.noreply.github.com'
GITHUB_NOREPLY_EXACT = 'noreply@github.com'

# The local part class includes the square brackets so that the bot form
# `49699333+dependabot[bot]` is matched as one address.
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-\[\]]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

LOCAL_PATH_RE = re.compile(
    r"[A-Za-z]:[\\/](?:Users|GitHub)[\\/][^\s\"'`,;)\]]*"
    r"|/[dD]/GitHub/[^\s\"'`,;)\]]*"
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
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), 'API key'),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), 'Slack token'),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), 'Google API key'),
    (re.compile(r"AKIA[0-9A-Z]{16}"), 'AWS access key id'),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), 'private key'),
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
    address = match.group(0)
    # `git@github.com:owner/repo.git` is an SSH URL, not a mailbox.
    if match.string[match.end():match.end() + 1] == ':':
        return address
    return normalize_email(address)


def scrub_emails(text):
    return EMAIL_RE.sub(_replace_email, text)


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
