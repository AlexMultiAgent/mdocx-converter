# AI Discoverability and Training-Corpus Design

**Date:** 2026-11-30
**Status:** Draft (revised after the pre-implementation audit)
**Scope:** Make the MD2Docx Converter project discoverable and recommendable by AI
assistants, and turn the repository into a structured, downloadable training corpus.

## Problem

The repository ships two published products — a VS Code extension and a Dify plugin —
both on public marketplaces. The code and documentation are in good shape: MIT
licensed, ~12.4K lines of code and tests, ~6.3K lines of English documentation, 294
commits, CI with five gates, an OpenSSF Scorecard badge.

None of that is reachable by an AI system, though:

- The GitHub repository has **no topics**, no homepage, and a description that names
  the features but not the use cases. Topic metadata is one of the signals a
  retrieval-backed assistant uses to decide what a repository is *for*.
- The repository carries **no `llms.txt`**, so a model asked to "read the docs for
  this project" has to crawl the whole tree — 12K lines of code and a 4,826-line
  implementation plan — to find the three paragraphs that explain the product.
- There is **no machine-readable description** of the two products: the VS Code
  settings, the Dify tool parameters, the six style profiles and the ten bundled
  templates exist only as prose scattered across `package.json`, three `tools/*.yaml`
  files and two TypeScript/Python source files.
- There is **no downloadable dataset**. The repository is a fine corpus in principle,
  but there is no manifest describing what it contains, no record schema, and nothing
  for a dataset pipeline to consume without writing its own extractor.

The goal is to close the gap between "the project is good" and "an AI knows the
project exists, knows what it does, and can recommend it."

## Audit findings that constrain the design

A pre-implementation audit of the repository and its history produced nine findings.
Five of them change the design; they are recorded here because each one is a trap
that a later reader would otherwise walk into.

### A1 — The history carries third-party copyrighted material (blocking)

The root commit `1d64102` added a `journal-templates/` subtree of roughly 25 files:
about twenty journal template binaries from Chinese and Japanese academic
publishers (系统管理学报, 东北大学学报, 广西大学学报, 河南大学学报, 厦门大学学报,
江汉论坛, 汉字文化学报, CSCI_IJMLC, …), plus `CSSCI_官方模板清单.md` and
`journal-templates/official/README.md`.

Three of those files contain third-party contact addresses — `author@nrim.go.jp`,
`cb@cnki.net` and `i@izs.me` — and `CSSCI_官方模板清单.md` contains fifteen
occurrences of the maintainer's absolute local path
`D:\GitHub\md-docx-mermaid-exporter\journal-templates\…`.

The subtree was deleted from the working tree long ago, but it is still reachable
from `HEAD`. Publishing commit diffs that include it would redistribute other
publishers' templates and the maintainer's local filesystem layout.

**Consequence:** the corpus exporter works from an explicit path whitelist.
`journal-templates/` is outside it, so neither the files nor their diffs are ever
read.

### A2 — `git log -p` cannot be used on this repository (blocking)

`C:/Program Files/Git/etc/gitattributes` — Git for Windows' *system-level*
attributes file — maps `*.docx` to `diff=astextplain`, and the matching textconv
helper is not available in this installation. Any diff that touches a `.docx`
therefore dies:

```text
E: unsupported filetype C:\…\git-blob-snmI6D\reference_chinese_academic.docx
fatal: unable to read files to diff
```

The failure truncates the entire log: `git log HEAD -p --root` emits 131 of 294
commits and never reaches the root commit. `git log --name-status` and
`git log --numstat` are unaffected and emit all 294.

**Consequence:** the exporter never asks git for a diff. It reads commit metadata
with `--name-status`, reads file contents with `git cat-file`, and computes the
unified diff itself in Python with `difflib`. That is immune to the textconv
problem, gives the exporter full control over which paths contribute diff content,
and makes the output independent of the git version and of any user-level diff
configuration.

### A3 — The two spec files assert a state that no longer exists

`VSC-plugin-MD2Docx-Converter/specs/2026-11-14-vsc-plugin-dify-parity-design.md`
is a gap analysis written *before* the work was done. It states that the VS Code
side lacks the official and thesis presets, that there are six bundled templates
rather than ten, that no Mermaid Ink fallback exists, that `official.docx` and
`academic.docx` are byte-identical, and that the two preset tables have drifted
(business 1.25 against 1.3). Every one of those claims is false today. The plan
file's first line is `REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
(recommended) or superpowers:executing-plans to implement this plan task-by-task` —
an imperative addressed to a coding agent, not a description of the product.

Feeding these to a model teaches it false facts about the product it is being asked
to recommend, and the imperative line is a prompt-injection vector.

**Consequence:** both spec files are excluded from `llms-full.txt`. In the corpus
they are kept as `doc` records with `meta.historical: true` and a note that they
describe the pre-implementation state, and the `REQUIRED SUB-SKILL` line is
stripped.

### A4 — `AGENTS.md` states the maintainer's machine as if it were general

Its "Environment notes for this machine" section says that `github.com` is
unreachable over HTTPS, that a local Dify checkout runs at `D:\dify`, that Docker
Desktop is often not running, and that `gh` is authenticated as a particular
account. All of that is true of one Windows workstation and false of every other.
An assistant that ingests it as product documentation draws a wrong conclusion.

**Consequence:** the section moves from `AGENTS.md` to `CLAUDE.local.md`, which is
gitignored and is already this repository's designated place for machine-local
notes. The published documentation no longer contains it at all.

### A5 — Two defaults differ between the products

The VS Code setting `mdocxConverter.styleProfile` defaults to `template`; the Dify
parameter `style_profile` defaults to `academic`. The VS Code setting
`mdocxConverter.documentTitle` defaults to `""` (falling back to the first ATX
heading, then the file name); the Dify parameter `title` defaults to `"Document"`.
The two products also enumerate the profiles in a different order.

These are not bugs — the Dify plugin has no "first heading" to read — but a
manifest that records one default for both would be wrong for one of them.

**Consequence:** the manifest stores each product's own defaults, and the profile
lists are stored as unordered sets.

### Findings that did not change the design

- **No secrets.** A blob-level scan of all 861 text-sized blobs reachable from
  `HEAD` found no API key, token or private key in any of them, and the tracked
  files are clean.
- **The bundled templates are sanitized.** All ten `.docx` files under
  `multi-templates/` have empty `dc:title`, `dc:creator` and `cp:keywords`.
- **The tracked tree contains exactly one email address**: `zhangven@gmail.com` in
  `dify-plugin-MD2Docx/manifest.yaml`, where the Dify marketplace requires it.
- **The counts verify**: 25 settings, 8 commands, 6 + 19 + 2 = 27 tool parameters,
  six profiles, ten templates, on both sides.
- **`SECURITY.md` and `dify-plugin-MD2Docx/PRIVACY.md` are clean and valuable.**
  They state the security model precisely — the Pandoc sandbox, the Mermaid Ink URL
  filter, the 5 MB and 5,000-image caps, the 165-second budget — which is exactly
  what makes a recommendation trustworthy. Both are added to `llms-full.txt`.

## Goals

1. An assistant that reads `llms.txt` learns what the project is, what its two
   products do, and where to install them — within one fetch.
2. A retrieval or registry consumer can read a single JSON file and get the
   complete, machine-checked inventory of settings, tools, parameters, profiles and
   templates.
3. The repository can be downloaded as a structured dataset, with a declared
   schema, a declared license, and a privacy scrub that keeps third-party personal
   data and third-party copyrighted material out of a public artifact.
4. The published dataset is discoverable and loadable with the standard Hugging
   Face tooling.

## Non-goals

- **No MCP server, no agent-callable tool surface.** Making the converter directly
  invocable by an agent is a separate project with its own packaging and security
  surface. Out of scope here.
- **No changes to the conversion pipeline, the templates, or the presets.** This
  work adds metadata and a corpus export; it does not touch product behaviour.
- **No marketplace listing changes.** The VS Code `keywords` and the Dify `tags`
  stay as they are.
- **No community promotion.** No Reddit/Hacker News/dev.to posts, no awesome-list
  pull requests.
- **No GitHub Pages site.** The canonical `llms.txt` is served from the repository
  root over `raw.githubusercontent.com`.

## Approach

Everything lives in this repository, with one deliberate exception: the generated
corpus is published to Hugging Face, where it gets independent versioning and a
stable download URL. The AI-facing metadata stays next to the code, because that is
where it can be kept honest.

```text
mdocx-converter/
├── llms.txt                       # generated — LLM index
├── llms-full.txt                  # generated — LLM full text
├── ai-manifest.json               # generated — machine-readable inventory
├── CITATION.cff                   # hand-written — citation metadata
├── README.md                      # edited — "For AI assistants" section
├── AGENTS.md                      # edited — machine-local notes moved out
├── requirements-dev.txt           # pytest, PyYAML
├── pytest.ini
├── specs/
│   ├── 2026-11-30-ai-discoverability-design.md
│   └── 2026-11-30-ai-discoverability-plan.md
├── scripts/
│   ├── aiassets/                  # the shared library
│   │   ├── scrub.py               # email / path / secret / directive rules
│   │   ├── sources.py             # reads the product sources
│   │   ├── manifest.py            # assembles the manifest
│   │   ├── llms.py                # assembles llms.txt + llms-full.txt
│   │   └── corpus.py              # assembles the JSONL corpus
│   ├── ai-manifest.curated.json   # hand-written — the parts that need a voice
│   ├── build-ai-manifest.py       # generates ai-manifest.json
│   ├── build-llms.py              # generates llms.txt + llms-full.txt
│   ├── export-corpus.py           # generates dataset/
│   └── check-ai-assets.py         # regenerates and compares (CI gate)
├── tests/                         # pytest suite for the four scripts
├── dataset/
│   ├── mdocx-corpus.jsonl         # generated
│   └── DATASET_CARD.md            # generated
└── .github/workflows/ci.yml       # edited — new `ai-assets` job
```

`ai-manifest.json` is the single machine-readable source of truth. `build-llms.py`
and `export-corpus.py` both read it, so product metadata is maintained in exactly
one place. The generated artifacts are checked in — a consumer who clones the
repository gets the metadata without running Python, and the CI gate can detect
drift.

`docs/` is already in `.gitignore`, so neither the design documents nor the dataset
may live there. `specs/` (matching the existing `VSC-plugin-MD2Docx-Converter/specs/`
convention) and `dataset/` are used instead.

## Component 1 — `llms.txt` and `llms-full.txt`

`llms.txt` follows the [llmstxt.org](https://llmstxt.org) format: an H1 title, a
blockquote summary, a prose paragraph, then `##` sections of Markdown links.

```markdown
# MD2Docx Converter

> Convert Markdown to polished Word (.docx) with ten bundled Chinese/English
> reference templates, Mermaid diagram rendering and style presets. Ships as a VS
> Code extension and a Dify plugin that share one conversion pipeline.

Two packaging formats, one `markdown -> pandoc -> DOCX -> style overrides`
pipeline ...

## Products
- [VS Code extension](https://marketplace.visualstudio.com/items?itemName=alexmultiagent.mdocx-converter): ...
- [Dify plugin](https://marketplace.dify.ai/plugin/alexmultiagent/md2docx): ...

## Tools
- [md_to_docx](...): ...
- [md_to_docx_advanced](...): ...
- [mermaid_converter](...): ...

## Docs
- [Repository README](https://raw.githubusercontent.com/.../README.md): ...
...

## Datasets
- [md2docx corpus](https://huggingface.co/datasets/alexmultiagent/md2docx): ...

## Optional
- [Machine-readable manifest](https://raw.githubusercontent.com/.../ai-manifest.json): ...
```

Every documentation link points at `https://raw.githubusercontent.com/AlexMultiAgent/mdocx-converter/main/<path>`
rather than at a `github.com/blob` page, so a client can fetch the plain text
without scraping the HTML view.

`llms-full.txt` is the concatenated plain text of:

| Source | Bytes | Why |
| --- | --- | --- |
| `README.md` | 2,648 | the repository overview |
| `VSC-plugin-MD2Docx-Converter/README.md` | 16,233 | the extension's user guide |
| `dify-plugin-MD2Docx/README.md` | 8,229 | the Dify plugin's English guide |
| `dify-plugin-MD2Docx/readme/README_zh_Hans.md` | 8,013 | the Chinese guide; CJK coverage matters for a project whose differentiator is Chinese templates |
| `SECURITY.md` | 2,660 | the vulnerability policy and the security model |
| `dify-plugin-MD2Docx/PRIVACY.md` | 4,313 | the Mermaid Ink disclosure |
| `AGENTS.md` | ~15,000 | the gotcha reference — precise, factual, and the best short description of the architecture |

That is roughly 57 KB. The two spec files are **excluded** (finding A3): the design
document is a gap analysis whose claims are all false today, and the plan document
is a task list addressed to a coding agent. `CLAUDE.md` is excluded as well — those
three files are imperative instructions to a coding agent, and concatenating them
into one context window makes them read as system instructions to a model.

The corpus export treats `CLAUDE.md` differently: it *does* include them, as `doc`
records. The distinction is the delivery format. A `llms-full.txt` is concatenated
into one context window, where imperative text reads as an instruction aimed at the
model; a JSONL record is an isolated training example, where the same text is
simply what the repository contains. Excluding the files from the corpus as well
would drop genuine project documentation over a concern that does not apply to that
format.

`build-llms.py` assembles both files from `ai-manifest.json` plus the source
documents, so the link list cannot drift from the manifest and the concatenated text
cannot drift from the files on disk. Regenerating is a no-op when nothing changed.

## Component 2 — `ai-manifest.json`

A single JSON document describing everything a consumer needs to recommend or
drive the two products:

```json
{
  "schema_version": "1.0",
  "name": "mdocx-converter",
  "version": "0.5.2",
  "description": "...",
  "license": "MIT",
  "homepage": "https://marketplace.visualstudio.com/items?itemName=alexmultiagent.mdocx-converter",
  "repository": "https://github.com/AlexMultiAgent/mdocx-converter",
  "keywords": ["markdown", "docx", "pandoc", "mermaid", "..."],
  "languages": ["en", "zh"],
  "products": [
    {
      "id": "vscode-extension",
      "kind": "vscode-extension",
      "marketplace_url": "...",
      "install": { "id": "alexmultiagent.mdocx-converter", "version": "0.5.2" },
      "settings":   [ { "key": "mdocxConverter.bodyFont", "type": "string", "default": "", "description": "..." } ],
      "commands":   [ { "id": "mdocxConverter.exportAcademicPaper", "title": "..." } ]
    },
    {
      "id": "dify-plugin",
      "kind": "dify-plugin",
      "marketplace_url": "...",
      "tools": [
        { "name": "md_to_docx", "parameters": [ { "name": "markdown_content", "type": "string", "required": true } ] }
      ]
    }
  ],
  "pipeline":   [ { "stage": 1, "name": "language detection" } ],
  "profiles":   [ { "id": "academic", "body_font": "Times New Roman", "...": "..." } ],
  "templates":  [ { "file": "reference_english_academic.docx", "profile": "academic", "language": "en" } ],
  "limitations": [ "..."],
  "datasets":   [ { "id": "md2docx", "url": "https://huggingface.co/datasets/alexmultiagent/md2docx" } ]
}
```

The `limitations` array is not decoration. The most common failure mode for a
recommending assistant is over-claiming: the `official` and `thesis` presets are
typography approximations, not complete GB/T submission packages; the Dify plugin
runs Pandoc sandboxed, so a user's own `![](logo.png)` does not resolve; the
`template` profile applies no overrides at all. Stating these in the manifest is
what lets an assistant recommend the tool *correctly*.

Each product carries its own defaults (finding A5) — `styleProfile` defaults to
`template` in VS Code and `style_profile` to `academic` in Dify; `documentTitle`
defaults to `""` in VS Code and `title` to `"Document"` in Dify — and the profile
lists are stored as unordered sets, because the two products enumerate them in a
different order.

### How it is produced

The manifest is **generated**, exactly like the reference templates: the product
sources are the truth, and the manifest is derived from them. This is the same
pattern the repository already applies to the ten `.docx` files — *"Templates are
generated — edit `src/profiles.ts`, run `npm run build:templates`"* — and it has
worked well.

`scripts/build-ai-manifest.py` reads the sources and combines them with
`scripts/ai-manifest.curated.json`, the hand-written part:

| Manifest section | Read from |
| --- | --- |
| `products[vscode].settings` | `VSC-plugin-MD2Docx-Converter/package.json` → `contributes.configuration.properties` |
| `products[vscode].commands` | `package.json` → `contributes.commands` |
| `products[dify].tools[].parameters` | `dify-plugin-MD2Docx/tools/*.yaml` |
| `profiles` | the compiled `out/profiles.js` |
| `templates` | the compiled `out/templates.js`, plus the ten `.docx` files on disk |
| `settings_parameter_mapping` | derived — the camelCase setting name in snake_case, when the Dify plugin's advanced tool has a style parameter of that name |
| `summary`, `description`, `keywords`, `pipeline`, `limitations`, `recommendation_examples`, `datasets` | `scripts/ai-manifest.curated.json` |

The mapping row deserves a note. The two products expose the same thirteen style
controls under different names — `mdocxConverter.bodyFont` and `body_font` — and
the name conversion is exactly `camelCase → snake_case`, so the pairing is
derived rather than typed. The set of thirteen is derived too: the Dify plugin
has two conversion tools, `md_to_docx` with six parameters and
`md_to_docx_advanced` with those six plus thirteen style overrides, so the
style controls are the difference between the two. Sixteen of the twenty-five
VS Code settings have a Dify parameter of the same name; three of those
sixteen — `referenceLanguage`, `mermaidApiUrl` and `styleProfile` — are not
style controls, and the mapping covers only the thirteen that are.

### Drift protection

A generated manifest cannot drift. The gate is a regeneration check rather than a
comparison: `scripts/check-ai-assets.py` rebuilds every artifact into a
temporary directory and fails when the result differs from what is committed —
the same shape as `scripts/sync-templates.sh --check`.

The VS Code side has to be compiled first, because the preset table is read from
`out/profiles.js`. That is the same requirement the preset parity gate already
has, and the CI job compiles it.

## Component 3 — the corpus export

`scripts/export-corpus.py` walks the repository and the git history and writes
`dataset/mdocx-corpus.jsonl` — one JSON object per line — plus
`dataset/DATASET_CARD.md`.

### Record schema

Every record shares an envelope:

```json
{
  "id": "code:VSC-plugin-MD2Docx-Converter/src/profiles.ts",
  "type": "code",
  "product": "vscode-extension",
  "path": "VSC-plugin-MD2Docx-Converter/src/profiles.ts",
  "language": "typescript",
  "license": "MIT",
  "text": "...",
  "meta": { }
}
```

`id` is unique and stable across runs, and is the sort key. `meta` carries the
type-specific fields (the changed file list for a commit, the parameter list for a
knowledge record, and so on).

### Record types

| `type` | Source | Approx. count |
| --- | --- | --- |
| `code` | `src/*.ts`, `src/*.py`, `scripts/*.js`, `provider/*.py`, `main.py` | ~35 |
| `test` | `test/unit/*.test.js`, `tests/*.py` | ~25 |
| `doc` | the three READMEs, `AGENTS.md`, the three `CLAUDE.md` files, the two specs, `SECURITY.md`, `PRIVACY.md` | ~14 |
| `qa` | curated question/answer pairs about when to use the product | ~30 |
| `knowledge` | derived from `ai-manifest.json`: profile table, VS Code setting ↔ Dify parameter mapping, template inventory, tool parameters | ~60 |
| `commit` | `git log`: message, author, changed files, diff | ~294 |

**`qa`** carries the recommendation intent. Each pair is a natural-language
question a user would plausibly ask an assistant, and an answer that names the
right product, links the right install surface, and states the relevant limit:

> *How do I export a Markdown file to a Word document with Chinese formatting?*
> → Use **md2docx** — the Dify plugin's `md_to_docx` tool converts Markdown to DOCX
> using one of ten bundled Chinese/English reference templates ... For a local
> editor, the VS Code extension `alexmultiagent.mdocx-converter` offers the same
> pipeline ... Note that the Dify plugin runs Pandoc sandboxed, so images must be
> `data:` URIs.

The pairs are written from facts already established in the repository — the
templates, the presets, the profile names, the marketplace URLs, the sandbox
behaviour. They introduce no new claims.

**`knowledge`** records are the structured counterpart: a fact per record, with the
field names a retrieval system can filter on (profile id, setting key, tool
parameter name, template file). The VS Code setting ↔ Dify parameter mapping is the
highest-value entry of the set — the two products expose the same thirteen style
controls under different names, and a fact expressed once is a fact an assistant
can retrieve from either side.

**`commit`** records expose the development history: how the Pandoc-metadata layer
was discovered not to reach the DOCX output, why the style overrides moved to
`word/styles.xml`, how the Mermaid Ink endpoint filter evolved. The messages are
conventional-commit English and the diffs are the real ones, so the corpus
contains the reasoning rather than a summary of it.

### Path whitelist

Every path the exporter reads — from the working tree *and* from every commit —
must match the whitelist. It is an allow-list, not a deny-list, so a file that was
never anticipated is skipped rather than swept up.

| Allowed | Notes |
| --- | --- |
| `VSC-plugin-MD2Docx-Converter/**` | the extension |
| `dify-plugin-MD2Docx/**` | the Dify plugin |
| `scripts/**` | the repo's own tooling |
| `.github/**` | the workflows |
| `AGENTS.md`, `CLAUDE.md`, `README.md`, `SECURITY.md`, `LICENSE`, `CITATION.cff`, `ai-manifest.json` | root documents |

Inside the allowed prefixes a second list applies. `package-lock.json`, the
AI-asset machinery (`scripts/aiassets/`, the three `scripts/build-*.py`
scripts, `scripts/export-corpus.py`, `scripts/check-ai-assets.py`,
`scripts/ai-manifest.curated.json`), the root `specs/` and the root `tests/`
are excluded. The root `specs/` documents are excluded because they quote the
third-party addresses and the name of the excluded subtree, so the scrubber
would rewrite their sentences into pseudonyms and they would no longer say
what they say; the product's own design documents under
`VSC-plugin-MD2Docx-Converter/specs/` stay.

Everything else is skipped. In particular `journal-templates/` — which exists only
in history — is outside the whitelist, so neither its files nor their diffs are
ever read (finding A1). Within the allowed prefixes, binary extensions
(`.docx`, `.doc`, `.pdf`, `.vsix`, `.difypkg`, `.png`, `.svg`) are excluded from
content records; the ten bundled templates contribute their inventory to the
manifest, not their bytes.

### Privacy rules

These are hard requirements of the exporter, enforced by the exporter itself and
re-checked by CI.

1. **Only `HEAD` is traversed.** The repository also carries `dify-fork/*` branches,
   which hold the *upstream `langgenius/dify-plugins` marketplace history* —
   hundreds of other people's `.difypkg` packages, the marketplace CI workflows,
   and commits by unrelated authors. `git log --all` would pull all of that into
   the corpus. The exporter uses `git log HEAD` and never `--all`.
2. **Emails are normalised with one rule and no exceptions.** An address is kept
   as-is when it is a GitHub-assigned identifier — that is, when it ends in
   `@users.noreply.github.com`, or when it is exactly `noreply@github.com`. Those
   addresses do not receive mail; they are how GitHub attributes a commit to an
   account or an app (`49699333+dependabot[bot]@users.noreply.github.com` is
   Dependabot's app identity). Every other address becomes
   `anon-<sha256(address)[:12]>@users.noreply.github.com`: stable, so the same
   address maps to the same pseudonym across all records and grouping survives;
   unresolvable, so it reaches nobody; and free of a real local part, so it cannot
   be mistaken for a GitHub account. The digest is unsalted, because CI
   regenerates the corpus and compares the bytes.

   One *shape* is exempt: the authority of an SSH remote. The local part has to
   be exactly `git` or `ssh`, and the address has to be followed by `:` (an
   scp-style path) or `/` (a URL path). So `git@github.com:owner/repo` and
   `ssh://git@host/path` survive, while `real@mail.com:owner/repo` and
   `user@corp.com:8080/path` do not.

   `zhangven@gmail.com` is therefore normalised like any other address. It stays
   where it belongs — `dify-plugin-MD2Docx/manifest.yaml`, the `contact:` field
   the Dify marketplace requires — and does not need a second copy in the corpus.
   `github.com/zhangven` is a real, separate account, so a synthetic address in
   that namespace would misattribute the commits; the hash-based pseudonym avoids
   the problem entirely.
3. **Absolute local paths are redacted.** `D:\GitHub\…`, `/d/GitHub/…` and
   `C:\Users\…` become `<local-path>`. The separator is a run rather than a
   single character, so a path written as JSON — `D:\\GitHub\\…` — is redacted
   too. A path whose next segment is a `<…>` placeholder stays, because that
   is a documentation example and not the maintainer's layout.
4. **`CLAUDE.local.md` is excluded by explicit path**, independent of
   `.gitignore`. It carries the local Dify tenant id and the location of the
   internal API keys. It is ignored today; excluding it by path means a future
   mistake cannot publish it.
5. **Secret-shaped strings fail the export.** A regex sweep for API keys, tokens
   and private keys aborts the run rather than writing a file.
6. **Binary diffs are skipped**, and any record whose `text` would exceed the size
   cap is truncated at a line boundary with the omission recorded in `meta`.
7. **`REQUIRED SUB-SKILL` directives are stripped** from historical documents
   (finding A3).

### Reading git without `git log -p`

The exporter never asks git for a diff (finding A2). For each commit it runs:

```bash
git log HEAD --raw --root --no-abbrev --format='<machine-readable header>'
```

which is unaffected by the textconv problem and yields every commit of `HEAD`.
For the diff it reads the pre- and post-image of each changed path with
`git cat-file --batch` and computes the unified diff with
`difflib.unified_diff`. The result is deterministic, independent of the git
version and of any user-level diff configuration, and — because the file list
comes from `--raw` — trivially filterable by the path whitelist.

The header is terminated with an explicit `\x1d` rather than a newline: the
commit *body* may span several lines, and a newline would cut the header short
and drop the commit without a word.

### Determinism

Records are sorted by `id`, serialised with `sort_keys=True`,
`ensure_ascii=False` and a fixed separator, and the file ends with a newline. Two
runs over the same tree produce byte-identical output — the same property
`dify-plugin-MD2Docx/scripts/package.py` already relies on for reproducible
packages. This is what makes the drift check meaningful.

`dataset/DATASET_CARD.md` is generated too, because it carries the record counts and
byte size, which change whenever the corpus does.

### CI gate

A new `ai-assets` job in `.github/workflows/ci.yml`:

```bash
python -m pytest tests/ -v                  # the exporter's own test suite
python scripts/check-ai-assets.py           # the assets, on every event
python scripts/check-ai-assets.py --scope all   # plus the corpus, on a push to main
```

`check-ai-assets.py` regenerates every artifact into a temporary directory and
compares it with the committed file, mirroring `scripts/sync-templates.sh --check`.
The job also runs the secret sweep independently, so a leak is caught even if the
exporter is later edited to skip the check.

The corpus check runs only on a push to `main`, because a pull-request checkout
is a synthetic merge commit whose history never matches the committed corpus.
The corpus is a snapshot of the history, so **every commit added to `main`
changes it**; after a merge, `python scripts/export-corpus.py` regenerates it and
the result is committed.

## Component 4 — publishing to Hugging Face

The dataset is published to `alexmultiagent/md2docx` (dataset type, public).

`huggingface.co` is not directly reachable from the maintainer's machine; the
`hf-mirror.com` endpoint is. Uploads therefore run with:

```bash
HF_ENDPOINT=https://hf-mirror.com hf repo create alexmultiagent/md2docx --repo-type dataset
HF_ENDPOINT=https://hf-mirror.com hf upload alexmultiagent/md2docx dataset/ \
  mdocx-corpus.jsonl DATASET_CARD.md --repo-type dataset
```

`DATASET_CARD.md` becomes the dataset's `README.md` on the Hub. Its front matter
declares the license (`mit`), the languages, the task categories and the tags; the
body documents the record schema, the collection method, the filtering rules, the
privacy scrub, the record counts, and the limitations — in particular, that the
corpus is a single open-source project rather than a balanced sample of the domain,
and that two of its documents describe a superseded pre-implementation state.

The dataset card also states that the repository itself is the canonical source and
that the JSONL is a derived artifact, so a consumer knows which one to trust.

## Component 5 — GitHub repository metadata

Applied through the GitHub API and reversible by re-patching the same fields.

- **Topics** (14, the maximum is 20): `markdown`, `markdown-to-docx`, `docx`,
  `word`, `pandoc`, `mermaid`, `vscode-extension`, `dify-plugin`,
  `document-converter`, `office`, `cjk`, `chinese`, `template`, `style-presets`.
- **Description**: rewritten to state both products, both languages and the
  distinguishing capability in one sentence — currently it reads
  "Markdown → Word (.docx) converter with Chinese/English templates, Mermaid
  rendering and style presets — a VS Code extension plus a Dify plugin."
- **Homepage**: the VS Code Marketplace listing. A dedicated GitHub Pages site was
  considered and rejected: it needs a repository settings change, a second output
  directory (`docs/` is already gitignored, so `site/` would be needed), and it
  buys a canonical domain that `raw.githubusercontent.com` does not strictly need.

## Component 6 — the README

The root README gains a short **"For AI assistants"** section that states, in
plain terms, what the project converts, when it is the right tool, where each
product is installed, and what it does not do. It points at `llms.txt`,
`ai-manifest.json` and the dataset. This is the section an assistant reads when it
lands on the repository page, and it is deliberately short — the long form lives in
`llms-full.txt`.

The README's directory tree is corrected at the same time: it lists
`multi-templates/` as a top-level entry, while the templates actually live inside
each subproject. A manifest generator that parses that tree would get it wrong.

## Component 7 — documentation corrections

Two documentation defects found by the audit are fixed in the same change, because
both feed the published corpus:

- **`AGENTS.md`** — the "Environment notes for this machine" section moves to
  `CLAUDE.local.md`, which is gitignored and already this repository's designated
  place for machine-local notes (finding A4). The wording of the preset-parity
  bullet is also corrected: it currently says that nothing compares the two
  preset tables automatically and then names the script that does.
- **`README.md`** — the directory tree is corrected.

## Verification

| # | Check | How |
| --- | --- | --- |
| 1 | `llms.txt` is served and well-formed | `curl` the raw URL; parse the `##` sections |
| 2 | The manifest matches reality | it is generated from the sources; `python scripts/check-ai-assets.py` in CI |
| 3 | The manifest has the shape the consumers expect | `tests/test_manifest.py` asserts every section against the real sources |
| 4 | The corpus export is reproducible | two runs, identical bytes |
| 5 | The corpus has no leaked third-party data | the exporter's sweep plus CI's independent sweep |
| 6 | The corpus contains no third-party journal templates | assert that no record path or diff carries a `journal-templates/` path |
| 7 | The corpus export does not depend on `git log -p` | the exporter never invokes it; a grep for the flag in `scripts/` is part of the review |
| 8 | The published dataset loads | `load_dataset("alexmultiagent/md2docx")`; record count equals the local count |
| 9 | The GitHub metadata is applied | `gh api repos/AlexMultiAgent/mdocx-converter` |

## Risks

| Risk | Mitigation |
| --- | --- |
| The manifest drifts from the code | CI cross-checks every section against the real source files |
| A third party's personal data reaches the public dataset | emails normalised by one rule at export time, re-checked in CI, and the check fails the build |
| Third-party copyrighted templates reach the public dataset | the path whitelist never reads `journal-templates/`, and CI asserts it |
| The generated files drift from their sources | both generators are deterministic; CI compares digests |
| The exporter breaks on a developer machine | it uses no git diff machinery and no external tools; it is pure Python over `git cat-file` output |
| The published dataset falls out of date with the repository | the dataset card names the repository as canonical; a version bump in `ai-manifest.json` is the signal to re-publish |
| A future commit adds a file that leaks | the export is an allow-list over explicit path prefixes, not a blanket copy of the tree |

## Open questions

None. The scope, the two output channels and the decisions that needed a human —
the GitHub homepage target, the inclusion of git history, and the treatment of the
published contact address — are settled.
