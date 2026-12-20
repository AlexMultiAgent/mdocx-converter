# Plugin Submission

## Plugin information

- **Author**: alexmultiagent
- **Plugin name**: md2docx
- **Version**: 0.5.3
- **Source repository**: https://github.com/AlexMultiAgent/mdocx-converter
- **Contact**: zhangven@gmail.com

## Submission type

- [ ] New plugin
- [x] Version update

## What changed

This updates `AlexMultiAgent/md2docx/MD2Docx.difypkg` from 0.5.2 to 0.5.3, built from the tagged source repository.

- The project is now licensed under Apache-2.0 (releases through 0.5.2 remain under MIT). The package now carries `NOTICE` and `THIRD-PARTY-NOTICES.md` alongside `LICENSE`.
- Custom templates receive every code style: each style is resolved by display name or style id independently (`SourceCode`, `VerbatimChar`, `Code`).
- The Mermaid Ink API URL is trimmed after validation, and the HTTP User-Agent now reports the version from `manifest.yaml` instead of a hard-coded value.
- Mermaid fence detection matches the VS Code extension: empty `mermaid` blocks are recognised and the info string is case-sensitive.
- A runtime package verifier (`scripts/verify_package.py`) and a Linux package smoke test through the official Dify plugin CLI (`scripts/smoke_package.py`) were added, with a `Dify package smoke` CI job covering the CLI stdio protocol.
- Runtime and CI maintenance: `lxml` stays at 6.2.1, the preset parity gate compares colour, line-spacing rule, monospace font and template layout, and the test suite is compatible with pytest 10.

There are no breaking changes: tool names, parameters, and the text/JSON/blob output contract are identical to 0.5.2. The Mermaid request and conversion limits are unchanged.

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
- The capabilities are unchanged from 0.5.2.

## Local validation

Commands and results, run on the 0.5.3 source tree:

```text
pytest tests/ -q
265 passed, 1 skipped (the opt-in live Mermaid Ink test)

python scripts/package.py --output MD2Docx.difypkg
Built successfully; 152,665 bytes compressed; 259,151 bytes uncompressed; 31 entries
SHA-256 79a6ef15e25b56e5246dff2a1866cb9802e87f49e6ac4162e4e293c4604f96ab

python scripts/verify_package.py MD2Docx.difypkg --source-root .
verified 31 runtime entries

dify-marketplace-toolkit validator/validate-difypkg.py MD2Docx.difypkg
Blocking failures: 0
```

The package archive has 31 entries: the 29 entries of 0.5.2 plus `NOTICE` and `THIRD-PARTY-NOTICES.md` from the Apache-2.0 relicense. Its byte order and zip metadata are deterministic (`scripts/package.py` fixes timestamps and modes, and repeated builds are byte-identical).

The `Dify package smoke` CI job on Ubuntu downloads the pinned Dify plugin CLI
0.6.15 (SHA-256 verified), loads the built `.difypkg` with
`dify plugin run <pkg> -m stdio -r json`, and invokes `md_to_docx` and
`mermaid_converter` over the CLI's stdio protocol. The smoke cases cover
deterministic error paths (empty Markdown, the 5,000-image limit, empty Mermaid
code) and one minimal Mermaid-disabled conversion, so they need no network.
For the DOCX blob the validator reassembles the CLI's 8 KiB `blob_chunk`
stream, decodes each chunk separately and checks the resulting ZIP before
confirming the output metadata. The CLI's local runtime creates
`.venv/bin/python`, a POSIX layout, so the
smoke invocation runs on Linux CI; on Windows its validator and pinned cases
are covered by `tests/test_smoke_package.py`.

The Marketplace toolkit validator reported 0 blocking failures. Its only
warnings were the Windows-host executable-permission artifact, the declared
`mermaid.ink` outbound domain, and the unpinned `dify-plugin` range fix.

## Reviewer notes

This is a version-update PR and changes exactly one file:

```text
AlexMultiAgent/md2docx/MD2Docx.difypkg
```

The package was built from the tagged 0.5.3 source tree and verified against it
with `scripts/verify_package.py` (every runtime entry matches the source tree
byte for byte). Release CI on `main` runs the Dify plugin matrix, package
verification, and the Linux package smoke job.
