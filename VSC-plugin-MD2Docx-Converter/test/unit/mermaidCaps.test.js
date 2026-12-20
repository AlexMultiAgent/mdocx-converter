'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const {
    createExtensionContext,
    createVscodeStub,
    loadExtension,
    makeTempDir,
    startFakeMermaidInkServer,
    withTimeout,
    writeFakePandoc
} = require('./support/vscode-stub.js');

const EXPORT_COMMAND_ID = 'mdocxConverter.exportToDocx';

// The extension creates its temporary directory in os.tmpdir(); give this test
// file a directory of its own so it can find the kept intermediate files.
const TEMP_ROOT = fs.mkdtempSync(path.join(os.tmpdir(), 'mdocx-caps-tmp-'));
process.env.TMPDIR = TEMP_ROOT;
process.env.TEMP = TEMP_ROOT;
process.env.TMP = TEMP_ROOT;
process.on('exit', () => {
    fs.rmSync(TEMP_ROOT, { recursive: true, force: true });
});

function runExport(stub, markdownPath) {
    const handler = stub.state.commands.get(EXPORT_COMMAND_ID);
    assert.ok(handler, 'the export command must be registered');
    return handler(stub.Uri.file(markdownPath));
}

function cleanupTempDirs() {
    for (const name of fs.readdirSync(TEMP_ROOT)) {
        fs.rmSync(path.join(TEMP_ROOT, name), { recursive: true, force: true });
    }
}

function readPreparedMarkdown(fileName) {
    const directories = fs.readdirSync(TEMP_ROOT)
        .filter((name) => name.startsWith('mdocx-converter-'));
    assert.equal(directories.length, 1, `expected one kept temp dir: ${JSON.stringify(directories)}`);
    return fs.readFileSync(path.join(TEMP_ROOT, directories[0], fileName), 'utf8');
}

function writeFakeMermaidCli(dir, outputBytes) {
    const helper = path.join(dir, 'fake-mmdc.js');
    fs.writeFileSync(
        helper,
        [
            "const fs = require('fs');",
            "const args = process.argv.slice(2);",
            "const output = args[args.indexOf('-o') + 1];",
            "fs.writeFileSync(output, Buffer.alloc(0));",
            `fs.truncateSync(output, ${outputBytes});`
        ].join('\n'),
        'utf8'
    );

    if (process.platform === 'win32') {
        const file = path.join(dir, 'fake-mmdc.cmd');
        fs.writeFileSync(
            file,
            '@echo off\r\n'
            + 'if "%1"=="--version" (echo fake-mmdc 1.0 & exit /b 0)\r\n'
            + `node "${helper}" %*\r\n`,
            'utf8'
        );
        return file;
    }

    const file = path.join(dir, 'fake-mmdc.sh');
    fs.writeFileSync(
        file,
        `#!/bin/sh\nif [ "$1" = "--version" ]; then echo "fake-mmdc 1.0"; exit 0; fi\n`
        + `node "${helper}" "$@"\n`,
        'utf8'
    );
    fs.chmodSync(file, 0o755);
    return file;
}

test('the export renders at most 50 Mermaid diagrams and keeps the rest as code blocks', async (t) => {
    cleanupTempDirs();
    const dir = makeTempDir('mdocx-caps-count-');
    t.after(() => {
        cleanupTempDirs();
        fs.rmSync(dir, { recursive: true, force: true });
    });

    const blocks = Array.from(
        { length: 51 },
        (_, index) => `\`\`\`mermaid\ngraph TD; A${index}-->B\n\`\`\``
    ).join('\n\n');
    const markdownPath = path.join(dir, 'doc.md');
    fs.writeFileSync(markdownPath, `# Title\n\n${blocks}\n`, 'utf8');

    const fakePandoc = writeFakePandoc(dir);
    let requests = 0;
    const server = await startFakeMermaidInkServer({
        onRequest: () => {
            requests += 1;
        }
    });
    t.after(() => server.close());

    const stub = createVscodeStub({
        config: {
            pandocPath: fakePandoc,
            mermaidRenderer: 'api',
            mermaidApiUrl: server.url,
            keepIntermediateFiles: true
        }
    });
    const extension = loadExtension(stub);
    extension.activate(createExtensionContext());

    await withTimeout(runExport(stub, markdownPath), 60000, 'export');

    assert.equal(requests, 50, 'only the first 50 diagrams may be rendered');
    const prepared = readPreparedMarkdown('doc.md');
    const imageReferences = prepared.match(/mermaid-assets\/diagram-/g) || [];
    const remainingBlocks = prepared.match(/```mermaid/g) || [];
    assert.equal(imageReferences.length, 50);
    assert.equal(remainingBlocks.length, 1);
    assert.ok(prepared.includes('A50-->B'), 'the 51st diagram must stay in the document as a code block');
    assert.ok(
        stub.state.outputLines.some((line) => line.includes('50-diagram limit')),
        `the output panel must report the diagram cap: ${JSON.stringify(stub.state.outputLines)}`
    );
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message.includes('exported successfully')),
        `the export must still succeed: ${JSON.stringify(stub.state.messages)}`
    );
});

test('the export refuses a rendered image that exceeds the 32MB total budget', async (t) => {
    cleanupTempDirs();
    const dir = makeTempDir('mdocx-caps-bytes-');
    t.after(() => {
        cleanupTempDirs();
        fs.rmSync(dir, { recursive: true, force: true });
    });

    const markdownPath = path.join(dir, 'doc.md');
    fs.writeFileSync(
        markdownPath,
        '# Title\n\n```mermaid\ngraph TD; A-->B\n```\n',
        'utf8'
    );

    const fakePandoc = writeFakePandoc(dir);
    const fakeMmdc = writeFakeMermaidCli(dir, 33 * 1024 * 1024);

    const stub = createVscodeStub({
        config: {
            pandocPath: fakePandoc,
            mermaidCliPath: fakeMmdc,
            mermaidRenderer: 'local',
            keepIntermediateFiles: true
        }
    });
    const extension = loadExtension(stub);
    extension.activate(createExtensionContext());

    await withTimeout(runExport(stub, markdownPath), 60000, 'export');

    const prepared = readPreparedMarkdown('doc.md');
    assert.equal((prepared.match(/mermaid-assets\/diagram-/g) || []).length, 0);
    assert.equal((prepared.match(/```mermaid/g) || []).length, 1);
    assert.ok(
        stub.state.outputLines.some((line) => line.includes('32MB')),
        `the output panel must report the byte cap: ${JSON.stringify(stub.state.outputLines)}`
    );
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message.includes('exported successfully')),
        `the export must still succeed: ${JSON.stringify(stub.state.messages)}`
    );
});
