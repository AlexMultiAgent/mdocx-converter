# CLAUDE.md
<!-- last_updated: 2026-12-31 -->

Monorepo for **MD2Docx Converter** — tools that export Markdown to Word documents with templates, Mermaid diagram rendering, and style presets.

## Project layout

| Directory | Description |
|---|---|
| `VSC-plugin-MD2Docx-Converter/` | VS Code extension — right-click `.md` → export DOCX |
| `dify-plugin-MD2Docx/` | Dify Tool plugin — `md_to_docx` / `md_to_docx_advanced` / `mermaid_converter` in Dify workflows |
| `scripts/` | `sync-templates.sh` (VSC → Dify template copy), `check-preset-parity.py` (preset drift gate) and `aiassets/` (the AI-asset generators) |
| `tests/` | The root test suite for the AI-asset generators — **not** the plugin suites, which live under each plugin |
| `dataset/` | The generated JSONL training corpus and its dataset card |
| `specs/` | Archived AI-discoverability design and implementation plan (historical; see `specs/README.md`) |
| `VSC-plugin-MD2Docx-Converter/specs/` | The parity design and implementation plan that produced the shared preset table |

Root files worth knowing: `pytest.ini` (`testpaths = tests`) and `requirements-dev.txt` (`pytest`, `PyYAML`) belong to the root suite; **each plugin also has its own `requirements-dev.txt`**, so `pip install -r requirements-dev.txt` resolves to whichever directory you are in. `.gitattributes` pins `ai-manifest.json`, `llms*.txt` and `dataset/*` to `-text`, because a line-ending conversion would make the drift gate report a difference that is not there.

Each subdirectory has its own `CLAUDE.md` with architecture details and build commands. `AGENTS.md` at the repo root is the gotcha cheat sheet — read it before changing either plugin. `CLAUDE.local.md` holds the machine-local notes (the local Dify instance, the Git Bash `docker` path quirks); it is gitignored, so never commit it.

## Build & test

```bash
# VS Code extension
cd VSC-plugin-MD2Docx-Converter
npm install
npm run compile          # tsc -p ./
npm run package          # vsce package → .vsix
npm test                 # compile + node:test unit suite (needs Node >= 22)
npm run test:e2e         # per-profile export check against the real pandoc (needs pandoc)
npm run build:templates  # regenerate multi-templates/ from src/profiles.ts

# Dify plugin
cd dify-plugin-MD2Docx
pip install -r requirements.txt            # runtime deps (pypandoc-binary bundles pandoc, no download)
pip install -r requirements-dev.txt        # dev deps (pytest)
python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('src').glob('*.py')]; print('Syntax OK')"
pytest tests/ -v                           # run test suite (pandoc provided by pypandoc-binary)
python scripts/package.py --output MD2Docx.difypkg   # build the plugin package
python scripts/verify_package.py MD2Docx.difypkg --source-root .   # runtime package contract
# Linux only: the Dify CLI's local runtime creates .venv/bin/python
python scripts/smoke_package.py MD2Docx.difypkg    # stdio smoke test through the official Dify CLI

# Templates (from the repo root)
bash scripts/sync-templates.sh              # copy the VSC templates into the Dify plugin
bash scripts/sync-templates.sh --check      # CI gate: fail when they drift

# Preset parity (from the repo root) — the VS Code side has to be compiled first
cd VSC-plugin-MD2Docx-Converter && npm run compile && cd ..
python scripts/check-preset-parity.py       # CI gate: fail when the two preset tables drift

# AI assets (from the repo root) — the VS Code side has to be compiled first
pip install -r requirements-dev.txt         # the ROOT one (pytest + PyYAML), not the Dify plugin's
python scripts/build-ai-manifest.py         # → ai-manifest.json
python scripts/build-llms.py                # → llms.txt, llms-full.txt
python scripts/export-corpus.py             # → dataset/mdocx-corpus.jsonl, dataset/DATASET_CARD.md
python scripts/check-ai-assets.py           # CI gate: fail when the generated assets drift
python scripts/check-ai-assets.py --scope all   # adds the corpus, which needs the full git history
python -m pytest tests/ -v                  # the root test suite
```

`CI` runs seven jobs on every push and pull request: the Dify pytest/package matrix (`dify_plugin` 0.9.0, 0.9.1, 0.11.0 and 0.11.1) with package-content verification, the Dify `Package smoke` job through the official CLI on ubuntu-latest, VS Code unit tests plus real-Pandoc E2E and VSIX build/upload, template sync, preset parity, the AI-asset drift gate, and npm/pip dependency audits (see `.github/workflows/ci.yml`).

The `dify-plugin` CLI is not on PyPI, so `pip` cannot install it. `scripts/package.py` remains the deterministic package builder CI uses; the plugin-daemon GitHub releases publish a standalone CLI binary that `ci.yml` downloads (version and SHA-256 pinned at workflow level) for the Linux `Package smoke` job. `scripts/verify_package.py` checks the archive against the source tree byte for byte, and `scripts/smoke_package.py` loads the built `.difypkg` through `dify plugin run` and invokes the tools over its stdio protocol. The Marketplace submission flow is in `dify-plugin-MD2Docx/docs/marketplace/README.md`.

## Releasing

- **VS Code extension**: `npm run package` → `.vsix` in `VSC-plugin-MD2Docx-Converter/`. Publishing is **automated**: `.github/workflows/publish.yml` fires on a `v*` tag push, re-runs the unit tests and the real-Pandoc E2E exports, builds the VSIX, publishes it through Marketplace **Trusted Publishing** (`npx @vscode/vsce@4.1.1 publish --oidc` — no PAT is stored anywhere), and attaches the same VSIX to a GitHub Release. The publisher's Trusted Publishing policy must name this repository and this workflow file. The workflow refuses to publish unless the tag equals the extension version **and** `dify-plugin-MD2Docx/manifest.yaml` carries the same version — the two products share one version line, so a tag that moved only one of them would ship a VSIX whose plugin counterpart does not exist. Historical tags: `v0.1.0`, `v0.4.0`, `v0.5.1`, `v0.5.2` and `v0.5.3` carry one, 0.2.0, 0.3.0 and 0.4.1 shipped untagged. **0.5.4 is the current version** — 0.5.0 was published on 2026-11-18, and the Marketplace rejects a republished version number, so every release needs a higher one. The release notes are the `### Changes in <version>` section of the extension README, not the root one: the release job runs with the extension directory as its working directory, so that is the file the workflow reads.
- **Dify plugin**: a `.difypkg` committed to `AlexMultiAgent/md2docx/` in the `AlexMultiAgent/dify-plugins` fork, pulled into upstream with a PR. One version-update PR = one `.difypkg` file. **The manifest version must be incremented** — the marketplace keys a release by it and rejects a resubmission that reuses or lowers the version. **The marketplace carries 0.5.3** — that is the version inside the `.difypkg` at `AlexMultiAgent/md2docx/` in `langgenius/dify-plugins`, so the next submission needs **0.5.4 or higher**. The rules are in `dify-plugin-MD2Docx/CLAUDE.md`.
- ⚠️ **Both products share one version line.** `VSC-plugin-MD2Docx-Converter/package.json` and `dify-plugin-MD2Docx/manifest.yaml` carry the **same** version, and a release bumps both. The unified line starts at **0.5.0** (2026-11-18), skipping the previously planned 0.4.2 and 0.0.6; **0.5.4** is what `package.json` and `manifest.yaml` say now.

## Architecture

```
Markdown text
  ├─ 1. Language detection (CJK vs Latin, first 20K chars)
  ├─ 2. Template resolution (built-in profile x language → 10 ref.docx)
  ├─ 3. Mermaid preprocessing (Dify: Mermaid Ink API → PNG as data: URIs;
  │        VS Code: mmdc locally, Mermaid Ink API as the fallback)
  ├─ 4. Pandoc conversion (gfm+raw_html → docx via --reference-doc; the Dify plugin runs it with --sandbox)
  └─ 5. Style overrides (font, size, spacing, margins, code styles)
```

⚠️ **Pandoc's `--metadata` font/size/spacing never reaches the DOCX.** With every bundled reference template, `word/document.xml` and `word/styles.xml` come out byte-identical with and without it — the template's own `docDefaults` set the base font. **Step 5 is the only layer that formats the document**; the metadata step only leaves a trail in `docProps/custom.xml`. Each plugin's style-system section documents the details.

⚠️ **The Dify plugin sandboxes pandoc.** `--sandbox` blocks URL fetches and local-file reads, so images in the Markdown must be `data:` URIs — Mermaid output is inlined that way automatically, but a user's own `![](logo.png)` no longer resolves. The VS Code extension is not sandboxed and still resolves local files via `--resource-path`.

Templates are at `multi-templates/` under each subdirectory. **Both plugins ship the same 10 files** — academic/technical/business/official/thesis × Chinese/English — generated from one declarative style table by the VS Code side's `scripts/build-templates.js`. The `template` profile reuses the academic pair; the other five have a template of their own.

⚠️ **Template sync note:** the VS Code extension is the primary source for templates. They are **generated** — edit `src/profiles.ts` (or `scripts/reference-base.docx`), run `npm run build:templates`, then `bash scripts/sync-templates.sh`. A hand edit to a `.docx` under `multi-templates/` is overwritten by the next build. `scripts/sync-templates.sh --check` (CI) fails when the two directories drift.

⚠️ **CJK ranges must be written as escapes.** The CJK ideograph ranges are spelled `\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF` (ASCII escapes \uXXXX — copy them as written, they are not placeholders). Written as literal characters the lower bound silently becomes U+8C48 instead of U+F900, and the range then swallows Hangul and Yi syllables — a Korean document gets the Chinese template. The two characters look identical in an editor, so never retype them: both plugins must carry the same byte sequence. ⚠️ **The parity gate does not check this** — `scripts/check-preset-parity.py` compares fonts, sizes, margins, line spacing and the template map, not the regex. Compare the two byte sequences by hand after touching either one.

## 模板修改流程 (Template modification workflow)

模板是**生成**出来的，不要手工编辑 `.docx`：

1. 改 `VSC-plugin-MD2Docx-Converter/src/profiles.ts` 里的 `PROFILE_PRESETS`（字体/字号/页边距）或 `TEMPLATE_LAYOUT`（版式）
2. `cd VSC-plugin-MD2Docx-Converter && npm run build:templates` 重新生成 `multi-templates/` 下的 10 个文件
3. `bash scripts/sync-templates.sh` 复制到 `dify-plugin-MD2Docx/multi-templates/`
4. 同一 PR 内同时提交两侧；`bash scripts/sync-templates.sh --check`（CI 会跑）在两侧不一致时失败
5. CI 会跑 `python scripts/check-preset-parity.py` 核对两端 preset 逐项一致；改了任一端后可本地运行同一命令快速定位漂移
6. 更新两边 `CLAUDE.md` 中的模板数量说明

## AI discoverability and the training corpus

The repository publishes machine-readable descriptions of itself and a JSONL training corpus. **All of them are generated — never hand-edit them.** A hand edit is overwritten by the next build, and the CI drift gate fails on the difference.

| File | Generated by | Derived from |
| --- | --- | --- |
| `ai-manifest.json` | `python scripts/build-ai-manifest.py` | the product sources + `scripts/ai-manifest.curated.json` |
| `llms.txt`, `llms-full.txt` | `python scripts/build-llms.py` | `ai-manifest.json` + the product docs |
| `dataset/mdocx-corpus.jsonl`, `dataset/DATASET_CARD.md` | `python scripts/export-corpus.py` | the working tree + the git history |

- **`scripts/ai-manifest.curated.json` is the only hand-written part.** It holds what cannot be derived from the code: the pipeline stages, the known limitations, the recommendation examples. `scripts/aiassets/manifest.py` merges it with what it reads from `package.json`, `manifest.yaml`, the tool YAMLs and the compiled preset table. When a claim stops being true, fix the claim there — not in the generated JSON.
- **Everything published passes through `scripts/aiassets/scrub.py`**: a mailbox becomes a stable pseudonym, an absolute local path becomes `<local-path>`, and a secret-shaped string aborts the export.
- **The corpus carries the git history**, read with `git log --raw` and `git cat-file --batch` and diffed with `difflib`. **Never use `git log -p` in this repository** — Git for Windows maps `*.docx` to a textconv driver that is not installed, and the command dies with `E: unsupported filetype`.
- **The corpus is scoped by an allow-list** (`scripts/aiassets/corpus.py`). The `journal-templates/` subtree an early commit carried — other publishers' journal templates — is outside it, and so are the AI-asset scripts themselves. A commit that touches nothing the corpus covers is skipped entirely.
- **The corpus records the commits that touch whitelisted paths, including the one that regenerates it — so regenerating and committing must be two steps.** Commit the source change first, *then* run `export-corpus.py`, then commit the regenerated `dataset/` **on its own**. A commit that only touches `dataset/` is invisible to the corpus (that path is outside the whitelist), which is what makes the second commit a fixed point: CI regenerates on top of it and gets bytes identical to what was committed. Fold the corpus into the same commit as the source change and CI fails with `dataset/mdocx-corpus.jsonl is stale`, because the checkout now contains a commit the committed corpus never saw.
- **The dataset is published** at `huggingface.co/datasets/alexmultiagent/md2docx` — public, `cardData` parses. It has to be uploaded **before** a push that changes the corpus: `ai-manifest.json` and `llms.txt` both link to it, and a push that outruns the upload points every assistant at content that is not there yet. Re-upload both the card and the corpus after regenerating with
  `hf upload alexmultiagent/md2docx dataset/DATASET_CARD.md README.md --repo-type dataset`
  and `hf upload alexmultiagent/md2docx dataset/mdocx-corpus.jsonl mdocx-corpus.jsonl --repo-type dataset`.
  ⚠️ **The card must land as `README.md`.** The Hub only renders a dataset card under that name; a file called `DATASET_CARD.md` is stored as an ordinary file, `cardData` comes back `null`, and the frontmatter (`license`, `language`, `task_categories`, `tags`) is silently dropped. The GitHub repository keeps the `DATASET_CARD.md` name. `task_categories` is validated against the Hub's official list — `text-to-text` is not on it.

## Git

- Main branch: `main`
- Repo: `https://github.com/AlexMultiAgent/mdocx-converter`
- ⚠️ **禁止在提交信息中添加 `Co-Authored-By: Claude ...` 等任何 Claude 共同作者标记。所有提交作者仅限 AlexMultiAgent。**
