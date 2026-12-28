'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const {
    createExtensionContext,
    createVscodeStub,
    loadExtension
} = require('./support/vscode-stub.js');

function createOutputRecorder() {
    const lines = [];
    return {
        lines,
        channel: {
            appendLine(line) {
                lines.push(String(line));
            },
            append(text) {
                lines.push(String(text));
            },
            clear() {
                lines.length = 0;
            },
            show() { },
            hide() { },
            dispose() { }
        }
    };
}

function createRuntime(overrides = {}) {
    const calls = {
        resolvePandoc: 0,
        resolveMermaidCli: 0,
        resolveExecutable: [],
        runCommand: [],
        createTerminal: []
    };
    const runtime = {
        platform: 'win32',
        async resolvePandoc() {
            calls.resolvePandoc += 1;
            return undefined;
        },
        async resolveMermaidCli() {
            calls.resolveMermaidCli += 1;
            return undefined;
        },
        async resolveExecutable(candidates, versionArgs) {
            calls.resolveExecutable.push({ candidates, versionArgs });
            return undefined;
        },
        async runCommand(command, args, options) {
            calls.runCommand.push({ command, args, options });
            return { stdout: '', stderr: '' };
        },
        createTerminal(name) {
            const terminal = { name, shown: false, text: [] };
            calls.createTerminal.push(terminal);
            return {
                show() {
                    terminal.shown = true;
                },
                sendText(text) {
                    terminal.text.push(String(text));
                }
            };
        },
        isCancelled() {
            return false;
        },
        ...overrides
    };
    return { runtime, calls };
}

function loadInstallCommands() {
    const stub = createVscodeStub();
    const extension = loadExtension(stub);
    extension.activate(createExtensionContext());
    return { stub, extension };
}

const INSTALLED_PANDOC = { command: 'C:/pandoc/pandoc.exe', versionLine: 'pandoc 3.5', useShell: false };
const INSTALLED_MMDC = { command: '/usr/local/bin/mmdc', versionLine: 'mmdc 11.0', useShell: false };

test('installPandoc reports an existing installation without running an installer', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime, calls } = createRuntime({
        resolvePandoc: async () => INSTALLED_PANDOC
    });

    await extension.installPandoc(output.channel, runtime);

    assert.equal(calls.runCommand.length, 0);
    assert.equal(calls.resolveExecutable.length, 0);
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message.includes('already installed')),
        `expected an already-installed notice: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installPandoc runs winget and reports the installed version', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    let pandocLookups = 0;
    const { runtime, calls } = createRuntime({
        platform: 'win32',
        resolvePandoc: async () => {
            pandocLookups += 1;
            return pandocLookups === 1 ? undefined : INSTALLED_PANDOC;
        },
        resolveExecutable: async (candidates, versionArgs) => {
            calls.resolveExecutable.push({ candidates, versionArgs });
            return { command: 'winget', versionLine: 'v1.9', useShell: false };
        },
        runCommand: async (command, args, options) => {
            calls.runCommand.push({ command, args, options });
            return { stdout: 'Successfully installed', stderr: '' };
        }
    });

    await extension.installPandoc(output.channel, runtime);

    assert.equal(calls.runCommand.length, 1);
    assert.equal(calls.runCommand[0].command, 'winget');
    assert.ok(calls.runCommand[0].args.includes('JohnMacFarlane.Pandoc'));
    assert.equal(stub.state.progress.options.title, 'Installing Pandoc');
    assert.ok(output.lines.includes('Successfully installed'));
    assert.ok(output.lines.includes('OK Pandoc: C:/pandoc/pandoc.exe'));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message === 'Pandoc installed: pandoc 3.5'),
        `expected the installed version notice: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installPandoc sends the Linux package manager command to a terminal', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime, calls } = createRuntime({
        platform: 'linux',
        resolveExecutable: async () => ({ command: '/usr/bin/apt-get', versionLine: 'apt 2.7', useShell: false })
    });

    await extension.installPandoc(output.channel, runtime);

    assert.equal(calls.runCommand.length, 0);
    assert.equal(calls.createTerminal.length, 1);
    const terminal = calls.createTerminal[0];
    assert.equal(terminal.shown, true);
    assert.deepEqual(terminal.text, ['sudo /usr/bin/apt-get install -y pandoc']);
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && /started in the terminal/.test(entry.message)),
        `expected the terminal notice: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installPandoc opens the install guide when no package manager is available', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime } = createRuntime({ platform: 'win32' });
    stub.state.messageResponses.push('Open Install Guide');

    await extension.installPandoc(output.channel, runtime);

    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'warning' && /could not be installed automatically/.test(entry.message)),
        `expected the manual install warning: ${JSON.stringify(stub.state.messages)}`
    );
    assert.deepEqual(stub.state.openedExternal, ['https://pandoc.org/installing.html']);
});

test('installPandoc reports a failed installation', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime } = createRuntime({
        platform: 'win32',
        resolveExecutable: async () => ({ command: 'winget', versionLine: 'v1.9', useShell: false }),
        runCommand: async () => {
            throw new Error('winget failed');
        }
    });

    await extension.installPandoc(output.channel, runtime);

    assert.ok(output.lines.includes('Pandoc installation failed: winget failed'));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'warning' && /open the installation guide/i.test(entry.message)),
        `expected the failure warning: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installPandoc reports a cancelled installation', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime } = createRuntime({
        platform: 'win32',
        resolveExecutable: async () => ({ command: 'winget', versionLine: 'v1.9', useShell: false }),
        runCommand: async () => {
            throw new Error('cancelled');
        },
        isCancelled: () => true
    });

    await extension.installPandoc(output.channel, runtime);

    assert.ok(output.lines.includes('Pandoc installation cancelled.'));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message === 'Pandoc installation cancelled.'),
        `expected the cancellation notice: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installMermaidCli runs npm install -g and reports the installed version', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    let mmdcLookups = 0;
    const { runtime, calls } = createRuntime({
        platform: 'win32',
        resolveMermaidCli: async () => {
            mmdcLookups += 1;
            return mmdcLookups === 1 ? undefined : INSTALLED_MMDC;
        },
        resolveExecutable: async (candidates, versionArgs) => {
            calls.resolveExecutable.push({ candidates, versionArgs });
            return { command: 'npm.cmd', versionLine: '10.9.0', useShell: true };
        },
        runCommand: async (command, args, options) => {
            calls.runCommand.push({ command, args, options });
            return { stdout: 'added 1 package', stderr: '' };
        }
    });

    await extension.installMermaidCli(output.channel, runtime);

    assert.equal(calls.resolveExecutable[0].candidates[0], 'npm.cmd');
    assert.equal(calls.runCommand.length, 1);
    assert.equal(calls.runCommand[0].command, 'npm.cmd');
    assert.deepEqual(calls.runCommand[0].args, ['install', '-g', '@mermaid-js/mermaid-cli']);
    assert.equal(stub.state.progress.options.title, 'Installing Mermaid CLI');
    assert.ok(output.lines.includes('added 1 package'));
    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'info' && entry.message === 'Mermaid CLI installed: mmdc 11.0'),
        `expected the installed version notice: ${JSON.stringify(stub.state.messages)}`
    );
});

test('installMermaidCli offers the Node.js download when npm is missing', async () => {
    const { stub, extension } = loadInstallCommands();
    const output = createOutputRecorder();
    const { runtime } = createRuntime({ platform: 'win32' });
    stub.state.messageResponses.push('Open Node.js Download');

    await extension.installMermaidCli(output.channel, runtime);

    assert.ok(
        stub.state.messages.some((entry) => entry.level === 'warning' && /Node\.js and npm/.test(entry.message)),
        `expected the Node.js warning: ${JSON.stringify(stub.state.messages)}`
    );
    assert.deepEqual(stub.state.openedExternal, ['https://nodejs.org/en/download']);
});
