/**
 * Install commands for Pandoc, resolved per platform.
 *
 * Pure module: no `vscode` import, so the platform table can be unit-tested
 * outside the Extension Host and shared by the command, the onboarding prompt
 * and the error messages.
 */

export type PandocPackageManager = 'winget' | 'brew' | 'apt-get' | 'dnf' | 'pacman';

export interface PandocInstaller {
    manager: PandocPackageManager;
    /** Executable names and well-known absolute paths, tried in order. */
    commandCandidates: string[];
    args: string[];
    /**
     * Whether the install needs an interactive terminal — a `sudo` password
     * prompt cannot be answered from the Extension Host.
     */
    interactive: boolean;
    /** Human-readable form of the install command, shown in messages and logs. */
    displayCommand: string;
}

export const PANDOC_INSTALL_GUIDE_URL = 'https://pandoc.org/installing.html';

/**
 * The installers that can install Pandoc on `platform`, in preference order.
 *
 * Windows uses winget and macOS uses Homebrew: both run unattended once the
 * command starts. The Linux package managers all need `sudo`, so the caller
 * runs them in an integrated terminal instead of capturing their output.
 */
export function getPandocInstallers(platform: NodeJS.Platform): PandocInstaller[] {
    if (platform === 'win32') {
        const args = [
            'install',
            '--id',
            'JohnMacFarlane.Pandoc',
            '--exact',
            '--source',
            'winget',
            '--accept-source-agreements',
            '--accept-package-agreements',
            '--silent'
        ];
        return [
            {
                manager: 'winget',
                commandCandidates: ['winget'],
                args,
                interactive: false,
                displayCommand: `winget ${args.join(' ')}`
            }
        ];
    }

    if (platform === 'darwin') {
        const args = ['install', 'pandoc'];
        return [
            {
                manager: 'brew',
                commandCandidates: ['brew', '/opt/homebrew/bin/brew', '/usr/local/bin/brew'],
                args,
                interactive: false,
                displayCommand: `brew ${args.join(' ')}`
            }
        ];
    }

    return [
        {
            manager: 'apt-get',
            commandCandidates: ['apt-get', '/usr/bin/apt-get'],
            args: ['install', '-y', 'pandoc'],
            interactive: true,
            displayCommand: 'sudo apt-get install -y pandoc'
        },
        {
            manager: 'dnf',
            commandCandidates: ['dnf', '/usr/bin/dnf'],
            args: ['install', '-y', 'pandoc'],
            interactive: true,
            displayCommand: 'sudo dnf install -y pandoc'
        },
        {
            manager: 'pacman',
            commandCandidates: ['pacman', '/usr/bin/pacman'],
            args: ['-S', '--noconfirm', 'pandoc'],
            interactive: true,
            displayCommand: 'sudo pacman -S --noconfirm pandoc'
        }
    ];
}

/**
 * The line to send to an integrated terminal for an interactive installer.
 *
 * The resolved executable wins over the bare manager name so that a package
 * manager outside the Extension Host's `PATH` still runs.
 */
export function buildTerminalInstallCommand(installer: PandocInstaller, resolvedCommand?: string): string {
    const command = resolvedCommand?.trim() || installer.manager;
    return `sudo ${command} ${installer.args.join(' ')}`;
}
