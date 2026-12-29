# Plugin Submission

## Plugin information

- **Author**: alexmultiagent
- **Plugin name**: md2docx
- **Version**: 0.5.4
- **Source repository**: https://github.com/AlexMultiAgent/mdocx-converter
- **Contact**: zhangven@gmail.com

## Submission type

- [ ] New plugin
- [x] Version update

## What changed

This updates `AlexMultiAgent/md2docx/MD2Docx.difypkg` from 0.5.3 to 0.5.4, built from the tagged source repository.

- The plugin description in both English and Chinese now says "Word (DOCX)", so the marketplace listing matches the terms users search for. The `tags` stay the core `utilities` and `productivity` categories.
- The manifest `version` and `meta.version` are bumped to 0.5.4.
- There are no changes to tool names, parameters, the conversion pipeline, the DOCX output contract, or runtime dependencies.

## Risk level

- [x] Low risk
- [ ] Medium risk
- [ ] High risk

## Required checks

- [x] I have read and followed the [Marketplace submission requirements](https://github.com/langgenius/dify-plugins/blob/main/docs/plugin-submission-requirements.md).
- [x] I have read and comply with the [Plugin Development Guidelines](https://docs.dify.ai/en/develop-plugin/publishing/standards/contributor-covenant-code-of-conduct).
- [x] I tested this plugin on Dify Community Edition and Dify Cloud, or documented any limitation below.
- [x] The package contains only files needed at runtime.
- [x] The package does not contain secrets, local credentials, `.env` files, `.git` directories, virtual environments, caches, logs, or IDE files.
- [x] The package does not contain executables or bundled binaries, or I explained why they are required below.
- [x] The plugin README includes setup steps, usage instructions, required APIs or credentials, connection requirements, and the source repository link.
- [x] The plugin includes `PRIVACY.md` or a hosted privacy policy, and `manifest.yaml` references it.
- [x] All user-facing text is primarily in English, with any localized README files following the [i18n guidance](https://docs.dify.ai/en/develop-plugin/features-and-specs/plugin-types/multilingual-readme).

## Security and privacy notes

- Mermaid source text is sent to `https://mermaid.ink` only when Mermaid rendering is enabled, or to the explicitly configured self-hosted Mermaid Ink host. Users can disable this with `mermaid_enabled=false`.
- The plugin creates temporary files for Mermaid images, Pandoc output, and a custom template when one is supplied. These files are removed after success or failure. Paths are kept in plugin logs and are not returned to callers.
- Pandoc runs with `--sandbox`. User Markdown cannot read arbitrary local files or trigger outbound image requests; images must use `data:` URIs.
- Configurable Mermaid hosts are checked before use. Loopback, unspecified, link-local, and common cloud metadata addresses are rejected; HTTP redirects are not followed. Private network hosts remain allowed for intentional self-hosted deployments.
- Input limits cap Markdown at 5 MB, image references at 5,000, Mermaid diagrams at 50, rendered Mermaid data at 32 MB, and Pandoc stderr at 1 MB.
- The package contains no credentials, secrets, bundled executables, or vendored Pandoc binary. Pandoc is provided by the `pypandoc-binary` dependency at install time.
- The capabilities are unchanged from 0.5.3.

## Local validation

Commands and results, run on the 0.5.4 source tree:

```text
pytest tests/ -q
265 passed, 1 skipped (the opt-in live Mermaid Ink test)

python scripts/package.py --output MD2Docx.difypkg
Built successfully; 152,671 bytes compressed; 258,917 bytes uncompressed; 31 entries
SHA-256 5dbb905c719c9d34f9f61f23c24106eca3b5fd993cbd48c207a101536508b625

python scripts/verify_package.py MD2Docx.difypkg --source-root .
verified 31 runtime entries

dify-marketplace-toolkit validator/validate-difypkg.py MD2Docx.difypkg
Blocking failures: 0
```

The package archive has 31 entries — the same entry set as 0.5.3. Only `manifest.yaml` and `provider/md2docx.yaml` carry content changes (description and version metadata); the runtime code, tool schemas and README files are byte-identical to 0.5.3. Its byte order and zip metadata are deterministic (`scripts/package.py` fixes timestamps and modes, and repeated builds are byte-identical).

The `Dify package smoke` CI job on Ubuntu downloads the pinned Dify plugin CLI 0.6.15 (SHA-256 verified), loads the built `.difypkg` with `dify plugin run <pkg> -m stdio -r json`, and invokes `md_to_docx` and `mermaid_converter` over the CLI's stdio protocol. The smoke cases cover deterministic error paths (empty Markdown, the 5,000-image limit, empty Mermaid code) and one minimal Mermaid-disabled conversion, so they need no network. The CLI's local runtime creates `.venv/bin/python`, a POSIX layout, so the smoke invocation runs on Linux CI; on Windows its validator and pinned cases are covered by `tests/test_smoke_package.py`.

The Marketplace toolkit validator reported 0 blocking failures. Its only warnings were the Windows-host executable-permission artifact, the declared `mermaid.ink` outbound domain, and the unpinned `dify-plugin` range fix.

## Reviewer notes

This is a version-update PR and changes exactly one file:

```text
AlexMultiAgent/md2docx/MD2Docx.difypkg
```

The package was built from the 0.5.4 source line and verified against it
with `scripts/verify_package.py` (every runtime entry matches the source tree
byte for byte). The post-tag commit only removes the standard numbers from the
manifest description text; no runtime code, tool schema, or dependency changed. Release CI on `main` runs the Dify plugin matrix, package
verification, and the Linux package smoke job.
