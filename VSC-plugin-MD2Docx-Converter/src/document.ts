import { promises as fsp } from 'fs';
import * as path from 'path';

const ATX_HEADING_REGEX = /^#{1,6}[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?\r?$/m;
const ILLEGAL_FILENAME_CHARS = /[<>:"/\\|?*\u0000-\u001f]/g;
const IGNORED_FOLDERS = new Set(['node_modules']);

/**
 * Blank CommonMark fenced code blocks while preserving their line breaks.
 *
 * A closing fence may use the same character repeated at least as many times
 * as the opener. Backtick and tilde fences may be indented by up to three
 * spaces. Masking the content prevents headings inside code from becoming the
 * document title without changing offsets outside the blocks.
 */
function maskFencedCodeBlocks(markdownText: string): string {
    let fence: { character: string; length: number } | undefined;

    return markdownText.split('\n').map((line) => {
        const carriageReturn = line.endsWith('\r') ? '\r' : '';
        const content = carriageReturn ? line.slice(0, -1) : line;
        let masked = false;

        if (fence) {
            const closing = /^ {0,3}(`+|~+)[ \t]*$/.exec(content);
            if (
                closing
                && closing[1][0] === fence.character
                && closing[1].length >= fence.length
            ) {
                fence = undefined;
            }
            masked = true;
        } else {
            const opening = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(content);
            if (opening && !(opening[1][0] === '`' && opening[2].includes('`'))) {
                fence = {
                    character: opening[1][0],
                    length: opening[1].length
                };
                masked = true;
            }
        }

        return masked ? `${' '.repeat(content.length)}${carriageReturn}` : line;
    }).join('\n');
}

export function extractDocumentTitle(markdownText: string): string | undefined {
    const match = ATX_HEADING_REGEX.exec(maskFencedCodeBlocks(markdownText));
    if (!match) {
        return undefined;
    }

    const title = match[1].trim();
    return title.length > 0 ? title : undefined;
}

export function resolveDocumentTitle(markdownText: string, configuredTitle: string, markdownPath: string): string {
    const configured = configuredTitle.trim();
    if (configured) {
        return configured;
    }

    const fromHeading = extractDocumentTitle(markdownText);
    if (fromHeading) {
        return fromHeading;
    }

    const fileName = markdownPath.replace(/^.*[\\/]/, '').replace(/\.[^.]+$/, '');
    return sanitizeFileName(fileName);
}

/**
 * Whether two file-system paths name the same file on `platform`.
 *
 * Windows paths are case-insensitive and may differ only in drive-letter
 * case between the explorer URI and an open document URI, so they are
 * resolved and lowercased before comparison. POSIX paths stay case-sensitive.
 */
export function isSameDocumentPath(left: string, right: string, platform: NodeJS.Platform = process.platform): boolean {
    if (platform === 'win32') {
        return path.win32.resolve(left).toLowerCase() === path.win32.resolve(right).toLowerCase();
    }

    return path.posix.resolve(left) === path.posix.resolve(right);
}

export function sanitizeFileName(name: string): string {
    const cleaned = name.replace(ILLEGAL_FILENAME_CHARS, '_').trim();
    return cleaned.length > 0 ? cleaned : 'document';
}

/**
 * Every `.md` file under `rootDir`, recursively.
 *
 * Hidden folders and `node_modules` are skipped, and symlinks are not
 * followed, so a link loop cannot turn the scan into an infinite walk. The
 * result is sorted so a batch export runs in the same order every time.
 */
export async function collectMarkdownFiles(rootDir: string): Promise<string[]> {
    const found: string[] = [];
    const stack = [rootDir];

    while (stack.length > 0) {
        const current = stack.pop();
        if (!current) {
            continue;
        }

        let entries;
        try {
            entries = await fsp.readdir(current, { withFileTypes: true });
        } catch {
            continue;
        }

        for (const entry of entries) {
            const fullPath = path.join(current, entry.name);
            if (entry.isDirectory()) {
                if (entry.name.startsWith('.') || IGNORED_FOLDERS.has(entry.name)) {
                    continue;
                }
                stack.push(fullPath);
            } else if (entry.isFile() && path.extname(entry.name).toLowerCase() === '.md') {
                found.push(fullPath);
            }
        }
    }

    found.sort();
    return found;
}
