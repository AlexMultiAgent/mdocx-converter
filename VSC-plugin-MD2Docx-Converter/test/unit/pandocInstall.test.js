'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const {
    buildTerminalInstallCommand,
    getPandocInstallers,
    PANDOC_INSTALL_GUIDE_URL
} = require('../../out/pandocInstall.js');

test('Windows installs Pandoc with winget unattended', () => {
    const installers = getPandocInstallers('win32');
    assert.equal(installers.length, 1);

    const [winget] = installers;
    assert.equal(winget.manager, 'winget');
    assert.equal(winget.interactive, false);
    assert.deepEqual(winget.commandCandidates, ['winget']);
    assert.ok(winget.args.includes('JohnMacFarlane.Pandoc'), JSON.stringify(winget.args));
    assert.ok(winget.args.includes('--accept-source-agreements'), JSON.stringify(winget.args));
    assert.ok(winget.args.includes('--accept-package-agreements'), JSON.stringify(winget.args));
});

test('macOS installs Pandoc with Homebrew and probes the common prefixes', () => {
    const installers = getPandocInstallers('darwin');
    assert.equal(installers.length, 1);

    const [brew] = installers;
    assert.equal(brew.manager, 'brew');
    assert.equal(brew.interactive, false);
    assert.deepEqual(brew.args, ['install', 'pandoc']);
    assert.ok(brew.commandCandidates.includes('/opt/homebrew/bin/brew'));
    assert.ok(brew.commandCandidates.includes('/usr/local/bin/brew'));
});

test('Linux lists apt-get, dnf and pacman as interactive installers', () => {
    const installers = getPandocInstallers('linux');
    assert.deepEqual(
        installers.map((installer) => installer.manager),
        ['apt-get', 'dnf', 'pacman']
    );
    assert.ok(installers.every((installer) => installer.interactive));
    assert.ok(installers.every((installer) => installer.displayCommand.startsWith('sudo ')));
});

test('the terminal command prefers the resolved executable over the bare manager name', () => {
    const [brew] = getPandocInstallers('darwin');
    assert.equal(buildTerminalInstallCommand(brew), 'sudo brew install pandoc');
    assert.equal(
        buildTerminalInstallCommand(brew, '/opt/homebrew/bin/brew'),
        'sudo /opt/homebrew/bin/brew install pandoc'
    );
});

test('the manual install guide points at pandoc.org', () => {
    assert.equal(PANDOC_INSTALL_GUIDE_URL, 'https://pandoc.org/installing.html');
});
