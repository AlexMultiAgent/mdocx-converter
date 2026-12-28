'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const {
    getMermaidCliInstaller,
    MERMAID_CLI_DOCS_URL,
    MERMAID_CLI_INSTALL_COMMAND,
    MERMAID_CLI_PACKAGE,
    NODE_DOWNLOAD_URL
} = require('../../out/mermaidInstall.js');

test('Windows installs the Mermaid CLI with npm.cmd', () => {
    const installer = getMermaidCliInstaller('win32');
    assert.equal(installer.manager, 'npm');
    assert.deepEqual(installer.commandCandidates, ['npm.cmd', 'npm']);
    assert.deepEqual(installer.args, ['install', '-g', MERMAID_CLI_PACKAGE]);
    assert.equal(installer.displayCommand, MERMAID_CLI_INSTALL_COMMAND);
});

test('POSIX installs the Mermaid CLI with npm', () => {
    const installer = getMermaidCliInstaller('linux');
    assert.deepEqual(installer.commandCandidates, ['npm']);
    assert.deepEqual(installer.args, ['install', '-g', '@mermaid-js/mermaid-cli']);
});

test('the install command text and guides are stable', () => {
    assert.equal(MERMAID_CLI_INSTALL_COMMAND, 'npm install -g @mermaid-js/mermaid-cli');
    assert.equal(MERMAID_CLI_DOCS_URL, 'https://github.com/mermaid-js/mermaid-cli');
    assert.equal(NODE_DOWNLOAD_URL, 'https://nodejs.org/en/download');
});
