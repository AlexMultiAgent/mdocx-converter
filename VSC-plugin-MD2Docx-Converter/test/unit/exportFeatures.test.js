'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const {
    createExtensionContext,
    createVscodeStub,
    loadExtension,
    makeTempDir,
    withTimeout,
    writeFakePandoc
} = require('./support/vscode-stub.js');

const EXPORT_COMMAND_ID = 'mdocxConverter.exportToDocx';
const EXPORT_FOLDER_COMMAND_ID = 'mdocxConverter.exportFolder';
const EXPORT_WITH_STYLE_PICKER_COMMAND_ID = 'mdocxConverter.exportWithStylePicker';

function createStubWithFakePandoc(dir) {
    const fakePandoc = writeFakePandoc(dir);
    const stub = createVscodeStub({ config: { pandocPath: fakePandoc, mermaidRenderer: 'local' } });
    const extension = loadExtension(stub);
    extension.activate(createExtensionContext());
    return stub;
}

test('a dirty Markdown document asks before exporting and stops when dismissed', async (t) => {
    const dir = makeTempDir('mdocx-dirty-dismiss-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'draft.md');
    fs.writeFileSync(markdownPath, '# Draft\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(markdownPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            return true;
        }
    });

    const handler = stub.state.commands.get(EXPORT_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(markdownPath)), 30000, 'dirty export');

    assert.equal(saveCalls, 0);
    assert.equal(fs.existsSync(path.join(dir, 'draft.docx')), false);
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'warning' && /unsaved changes/.test(entry.message)),
        `the user must be asked about unsaved changes: ${JSON.stringify(stub.state.messages)}`
    );
    assert.equal(stub.state.progress.tokenSource, undefined, 'a dismissed prompt must not start an export');
});

test('choosing Save and Export saves the document and then exports it', async (t) => {
    const dir = makeTempDir('mdocx-dirty-save-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'draft.md');
    fs.writeFileSync(markdownPath, '# Old\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(markdownPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            fs.writeFileSync(markdownPath, '# Saved\n', 'utf8');
            return true;
        }
    });
    stub.state.messageResponses.push('Save and Export');

    const handler = stub.state.commands.get(EXPORT_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(markdownPath)), 30000, 'save and export');

    assert.equal(saveCalls, 1);
    assert.ok(fs.existsSync(path.join(dir, 'draft.docx')), 'the document must be exported');
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && /exported successfully/.test(entry.message)),
        `the export has to report success: ${JSON.stringify(stub.state.messages)}`
    );
});

test('Export Saved Version keeps the disk content and does not save', async (t) => {
    const dir = makeTempDir('mdocx-dirty-saved-version-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'draft.md');
    fs.writeFileSync(markdownPath, '# On Disk\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(markdownPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            return true;
        }
    });
    stub.state.messageResponses.push('Export Saved Version');

    const handler = stub.state.commands.get(EXPORT_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(markdownPath)), 30000, 'saved version export');

    assert.equal(saveCalls, 0);
    assert.ok(fs.existsSync(path.join(dir, 'draft.docx')));
    assert.ok(
        stub.state.outputLines.some((line) => /saved version/.test(line)),
        `the output should say the saved version is exported: ${JSON.stringify(stub.state.outputLines)}`
    );
});

test('the folder command exports every Markdown file under the folder', async (t) => {
    const dir = makeTempDir('mdocx-folder-export-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    fs.mkdirSync(path.join(dir, 'nested'), { recursive: true });
    fs.writeFileSync(path.join(dir, 'one.md'), '# One\n', 'utf8');
    fs.writeFileSync(path.join(dir, 'nested', 'two.md'), '# Two\n', 'utf8');
    fs.writeFileSync(path.join(dir, 'notes.txt'), 'ignored\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    assert.ok(handler, 'the exportFolder command must be registered');
    await withTimeout(handler(stub.Uri.file(dir)), 60000, 'folder export');

    assert.ok(fs.existsSync(path.join(dir, 'one.docx')));
    assert.ok(fs.existsSync(path.join(dir, 'nested', 'two.docx')));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && /Exported 2 DOCX file/.test(entry.message)),
        `the batch should report its summary: ${JSON.stringify(stub.state.messages)}`
    );
});

test('the folder command asks for a folder when invoked without a URI', async (t) => {
    const dir = makeTempDir('mdocx-folder-dialog-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    fs.writeFileSync(path.join(dir, 'doc.md'), '# Doc\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    stub.state.openDialogResponses.push([stub.Uri.file(dir)]);
    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(), 60000, 'folder dialog export');

    assert.equal(stub.state.openDialogCalls.length, 1);
    assert.equal(stub.state.openDialogCalls[0].canSelectFolders, true);
    assert.ok(fs.existsSync(path.join(dir, 'doc.docx')));
});

test('the folder command reports an empty folder', async (t) => {
    const dir = makeTempDir('mdocx-folder-empty-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const stub = createStubWithFakePandoc(dir);
    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(dir)), 30000, 'empty folder export');

    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && /No Markdown/.test(entry.message)),
        `an empty folder must be reported: ${JSON.stringify(stub.state.messages)}`
    );
});

test('the style picker exports with the chosen profile and template language', async (t) => {
    const dir = makeTempDir('mdocx-style-picker-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'doc.md');
    fs.writeFileSync(markdownPath, '# English content\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    stub.state.quickPickResponses.push(
        (items) => items.find((item) => item.profile === 'official'),
        (items) => items.find((item) => item.referenceLanguage === 'chinese')
    );

    const handler = stub.state.commands.get(EXPORT_WITH_STYLE_PICKER_COMMAND_ID);
    assert.ok(handler, 'the exportWithStylePicker command must be registered');
    await withTimeout(handler(stub.Uri.file(markdownPath)), 30000, 'style picker export');

    assert.equal(stub.state.quickPickCalls.length, 2);
    assert.ok(fs.existsSync(path.join(dir, 'doc.docx')));
    assert.ok(
        stub.state.outputLines.some((line) => line.includes('reference_chinese_official.docx')),
        `the chosen official/chinese template must be used: ${JSON.stringify(stub.state.outputLines)}`
    );
});

test('the style picker stops when a pick is cancelled', async (t) => {
    const dir = makeTempDir('mdocx-style-picker-cancel-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'doc.md');
    fs.writeFileSync(markdownPath, '# Doc\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    stub.state.quickPickResponses.push(undefined);

    const handler = stub.state.commands.get(EXPORT_WITH_STYLE_PICKER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(markdownPath)), 30000, 'cancelled style picker');

    assert.equal(stub.state.progress.tokenSource, undefined, 'cancelling the picker must not export');
    assert.equal(fs.existsSync(path.join(dir, 'doc.docx')), false);
});

test('batch export asks about open dirty files and stops when dismissed', async (t) => {
    const dir = makeTempDir('mdocx-folder-dirty-dismiss-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'draft.md');
    fs.writeFileSync(markdownPath, '# Draft\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(markdownPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            return true;
        }
    });

    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(dir)), 30000, 'dirty folder export');

    assert.equal(saveCalls, 0);
    assert.equal(fs.existsSync(path.join(dir, 'draft.docx')), false);
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'warning' && /open Markdown file/.test(entry.message)),
        `the user must be asked about dirty files in the batch: ${JSON.stringify(stub.state.messages)}`
    );
    assert.equal(stub.state.progress.tokenSource, undefined, 'a dismissed prompt must not start the batch');
});

test('batch export Save and Export saves the dirty files before exporting', async (t) => {
    const dir = makeTempDir('mdocx-folder-dirty-save-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const dirtyPath = path.join(dir, 'dirty.md');
    const cleanPath = path.join(dir, 'clean.md');
    fs.writeFileSync(dirtyPath, '# Old Dirty\n', 'utf8');
    fs.writeFileSync(cleanPath, '# Clean\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(dirtyPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            fs.writeFileSync(dirtyPath, '# Saved Dirty\n', 'utf8');
            return true;
        }
    });
    stub.state.messageResponses.push('Save and Export');

    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(dir)), 60000, 'save folder export');

    assert.equal(saveCalls, 1);
    assert.ok(fs.existsSync(path.join(dir, 'dirty.docx')));
    assert.ok(fs.existsSync(path.join(dir, 'clean.docx')));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && /Exported 2 DOCX file/.test(entry.message)),
        `the batch should finish exporting both files: ${JSON.stringify(stub.state.messages)}`
    );
});

test('batch export Export Saved Versions keeps the disk content and does not save', async (t) => {
    const dir = makeTempDir('mdocx-folder-dirty-saved-version-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    const markdownPath = path.join(dir, 'draft.md');
    fs.writeFileSync(markdownPath, '# On Disk\n', 'utf8');

    const stub = createStubWithFakePandoc(dir);
    let saveCalls = 0;
    stub.workspace.textDocuments.push({
        uri: stub.Uri.file(markdownPath),
        isDirty: true,
        async save() {
            saveCalls += 1;
            return true;
        }
    });
    stub.state.messageResponses.push('Export Saved Versions');

    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(dir)), 60000, 'saved versions folder export');

    assert.equal(saveCalls, 0);
    assert.ok(fs.existsSync(path.join(dir, 'draft.docx')));
    assert.ok(
        stub.state.outputLines.some((line) => /saved versions/.test(line)),
        `the output should say saved versions are exported: ${JSON.stringify(stub.state.outputLines)}`
    );
});

test('a failed batch file is summarised with a Show Output action', async (t) => {
    const dir = makeTempDir('mdocx-folder-failure-');
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));

    fs.writeFileSync(path.join(dir, 'good.md'), '# Good\n', 'utf8');
    fs.writeFileSync(path.join(dir, 'bad.md'), '# Bad\n', 'utf8');
    // The output path of bad.md is an existing directory, so publishing the
    // finished staging file fails while good.md still exports.
    fs.mkdirSync(path.join(dir, 'bad.docx'));

    const stub = createStubWithFakePandoc(dir);
    stub.state.messageResponses.push('Show Output');

    const handler = stub.state.commands.get(EXPORT_FOLDER_COMMAND_ID);
    await withTimeout(handler(stub.Uri.file(dir)), 60000, 'partial failure folder export');

    for (let attempt = 0; attempt < 20 && stub.state.outputShowCalls < 2; attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, 10));
    }

    assert.ok(fs.existsSync(path.join(dir, 'good.docx')));
    const summary = stub.state.messages.find(
        (entry) => entry.level === 'warning' && /1 failed/.test(entry.message)
    );
    assert.ok(summary, `the failure summary must be shown: ${JSON.stringify(stub.state.messages)}`);
    assert.ok(summary.items.includes('Show Output'), `the summary must offer Show Output: ${JSON.stringify(summary.items)}`);
    assert.ok(
        stub.state.outputShowCalls >= 2,
        `clicking Show Output must show the output channel again: ${stub.state.outputShowCalls}`
    );
});
