/**
 * Install command for the Mermaid CLI (`mmdc`), resolved per platform.
 *
 * The CLI is an optional dependency: when it is missing the extension falls
 * back to the Mermaid Ink API (or keeps the diagram as a code block). This
 * module only describes how to install it, so the platform table stays
 * unit-testable outside the Extension Host.
 */

export interface MermaidCliInstaller {
    manager: 'npm';
    /** Executable names, tried in order. */
    commandCandidates: string[];
    args: string[];
    displayCommand: string;
}

export const MERMAID_CLI_PACKAGE = '@mermaid-js/mermaid-cli';
export const MERMAID_CLI_INSTALL_COMMAND = `npm install -g ${MERMAID_CLI_PACKAGE}`;
export const MERMAID_CLI_DOCS_URL = 'https://github.com/mermaid-js/mermaid-cli';
export const NODE_DOWNLOAD_URL = 'https://nodejs.org/en/download';

export function getMermaidCliInstaller(platform: NodeJS.Platform): MermaidCliInstaller {
    return {
        manager: 'npm',
        // Windows installs npm as `npm.cmd`, which has to run through cmd.exe.
        commandCandidates: platform === 'win32' ? ['npm.cmd', 'npm'] : ['npm'],
        args: ['install', '-g', MERMAID_CLI_PACKAGE],
        displayCommand: MERMAID_CLI_INSTALL_COMMAND
    };
}
