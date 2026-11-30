"""Scrubbing rules for everything this repository publishes.

Every string that leaves through ``llms.txt``, ``llms-full.txt`` or the JSONL
corpus passes through this module first.  The rules are deliberately narrow:
they remove what cannot be published and leave everything else alone.

The email rule has no per-address exception list.  An address that GitHub
itself assigns — one ending in ``@users.noreply.github.com``, or exactly
``noreply@github.com`` — is kept, because it does not receive mail and it is
how GitHub attributes a commit to an account or an app.  One *shape* is exempt
as well: the authority of an SSH remote, which is a user name for a git host
rather than a mailbox.  Everything else becomes
``anon-<digest>@users.noreply.github.com``: stable, so the same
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

# The user name of an SSH remote.  `git` and `ssh` are what a git host is
# addressed as; they are not mailboxes.
SSH_USER_NAMES = ('git', 'ssh')

# A path under `Users\` whose next segment is a `<…>` placeholder is a
# documentation example, not the maintainer's layout, so it is left alone.
#
# The separator is a run, not a single character: a Windows path that appears
# inside a JSON snippet is written with doubled backslashes, and a rule that
# expects one separator misses every such path.  `(?![\\/])` keeps the run
# maximal -- without it the engine gives a separator back and the placeholder
# guard below is applied to the wrong character.
LOCAL_PATH_RE = re.compile(
    r"[A-Za-z]:[\\/]+(?:Users[\\/]+(?![\\/])(?!<)|GitHub[\\/]+)[^\s\"'`,;)\]:]*"
    r"|/[dD]/GitHub[\\/]+[^\s\"'`,;)\]:]*"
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
    """Normalise a mailbox, unless the match is an SSH remote's authority.

    An SSH authority is recognised by shape, not by a list of hosts: the
    local part is exactly ``git`` or ``ssh`` and the address is followed by
    a colon (an scp-style path) or a slash (a URL path).  Everything else is
    a mailbox and is normalised -- including ``real@mail.com:owner/repo``
    and ``user@corp.com:8080/path``, which only look like remotes.
    """
    address = match.group(0)
    local = address.split('@', 1)[0].lower()
    following = match.string[match.end():match.end() + 1]
    if local in SSH_USER_NAMES and following in (':', '/'):
        return address
    return normalize_email(address)


def scrub_emails(text):
    """Replace mailboxes with pseudonyms, leaving SSH authorities intact."""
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
