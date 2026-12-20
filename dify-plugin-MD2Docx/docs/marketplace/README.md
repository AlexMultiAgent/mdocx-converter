# Dify Marketplace Release Flow

This project follows the Marketplace process documented by
[`langgenius/dify-plugins`](https://github.com/langgenius/dify-plugins):

1. Increment the shared product version in `dify-plugin-MD2Docx/manifest.yaml`
   (top-level `version` and `meta.version`), `VSC-plugin-MD2Docx-Converter/package.json`
   (and `package-lock.json`), `CITATION.cff`, `SECURITY.md`, the root `CLAUDE.md`
   version notes, and add the `### Changes in <version>` section to
   `VSC-plugin-MD2Docx-Converter/README.md`. The two products share one version line.
2. Run the full test, package, package-verification and smoke gates:

   ```bash
   cd dify-plugin-MD2Docx
   pytest tests/ -q
   python scripts/package.py --output MD2Docx.difypkg
   python scripts/verify_package.py MD2Docx.difypkg --source-root .
   # Linux only: the Dify CLI's local runtime creates .venv/bin/python
   python scripts/smoke_package.py MD2Docx.difypkg
   ```

3. Validate the package with the Marketplace toolkit:

   ```bash
   python /path/to/dify-marketplace-toolkit/validator/validate-difypkg.py \
     MD2Docx.difypkg --pr-body-file docs/marketplace/PR_BODY_v<version>.md
   ```

   The bar is `Blocking failures: 0`. `scripts/smoke_package.py` covers the
   official CLI's stdio protocol and runs in the `Dify package smoke` CI job on
   ubuntu-latest.
4. Regenerate the training corpus (separate commit touching only `dataset/`),
   upload the dataset to Hugging Face, then push `main`, push the `vX.Y.Z` tag,
   and confirm the CI matrix and the publish workflow are green.
5. Fork `langgenius/dify-plugins` and update
   `AlexMultiAgent/md2docx/MD2Docx.difypkg` with the new package built from the
   tagged source tree.
6. Open a Marketplace PR against `main` using the official template and
   `docs/marketplace/PR_BODY_v<version>.md` as the body.

For version updates, the Marketplace requires the PR to contain exactly one
changed file: `AlexMultiAgent/md2docx/MD2Docx.difypkg`. Source changes remain in
this repository. Do not include local paths, credentials, caches, or unrelated
cleanup in the Marketplace PR.

Official references:

- [Marketplace publishing process](https://github.com/langgenius/dify-plugins#publishing-to-dify-marketplace)
- [Marketplace curation policy](https://github.com/langgenius/dify-plugins/blob/main/docs/marketplace-curation-policy.md)
- [Plugin submission requirements](https://github.com/langgenius/dify-plugins/blob/main/docs/plugin-submission-requirements.md)
- [Marketplace PR template](https://github.com/langgenius/dify-plugins/blob/main/.github/pull_request_template.md)
