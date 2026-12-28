import * as vscode from 'vscode';
import type { CancellationToken } from 'vscode';
import * as path from 'path';
import * as os from 'os';
import * as fs from 'fs';
import { promises as fsp } from 'fs';
import { spawn } from 'child_process';
import { randomUUID } from 'crypto';
import AdmZip = require('adm-zip');
import { normalizeReferenceLanguageSetting, resolveReferenceLanguage } from './language';
import type { ReferenceLanguage, ReferenceLanguageSetting } from './language';
import {
    buildPandocMetadata as buildProfileMetadata,
    normalizeStyleProfile,
    normalizeNumericOverride,
    resolveMarginsMm
} from './profiles';
import type { StyleProfile } from './profiles';
import type { MermaidBlock } from './mermaid';
import { buildDocxStyleOverrides, upsertStyleOverride, upsertXmlAttribute, normalizeDocxStyleOrder } from './docxStyles';
import type { DocxStyleOverride } from './docxStyles';
import { findDocxPart } from './docxParts';
import { getBundledReferenceDocxCandidates } from './templates';
import { collectMarkdownFiles, isSameDocumentPath, resolveDocumentTitle } from './document';
import { execExecutable, shouldRunThroughShell, ProcessCancelledError, DEFAULT_MAX_BUFFER } from './process';
import { buildTerminalInstallCommand, getPandocInstallers, PANDOC_INSTALL_GUIDE_URL } from './pandocInstall';
import { getMermaidCliInstaller, MERMAID_CLI_DOCS_URL, MERMAID_CLI_INSTALL_COMMAND, NODE_DOWNLOAD_URL } from './mermaidInstall';
import { mapWithConcurrency, MERMAID_TOTAL_BUDGET_MS, MermaidRenderBudget, createMermaidFileName, findMermaidBlockAtPosition, isPngImage, normalizeMermaidOutputFormat, parseMermaidBlocks, renderMermaidViaInk, renderMermaidWithRetry, validateMermaidApiUrl } from './mermaid';

const OUTPUT_CHANNEL_NAME = 'mdocx-converter';
const EXPORT_COMMAND_ID = 'mdocxConverter.exportToDocx';
const EXPORT_ACADEMIC_PAPER_COMMAND_ID = 'mdocxConverter.exportAcademicPaper';
const EXPORT_TECHNICAL_DOCUMENT_COMMAND_ID = 'mdocxConverter.exportTechnicalDocument';
const EXPORT_BUSINESS_REPORT_COMMAND_ID = 'mdocxConverter.exportBusinessReport';
const EXPORT_OFFICIAL_DOCUMENT_COMMAND_ID = 'mdocxConverter.exportOfficialDocument';
const EXPORT_THESIS_COMMAND_ID = 'mdocxConverter.exportThesis';
const RENDER_MERMAID_COMMAND_ID = 'mdocxConverter.renderMermaidToImage';
const CHECK_ENVIRONMENT_COMMAND_ID = 'mdocxConverter.checkEnvironment';
const INSTALL_PANDOC_COMMAND_ID = 'mdocxConverter.installPandoc';
const EXPORT_FOLDER_COMMAND_ID = 'mdocxConverter.exportFolder';
const EXPORT_WITH_STYLE_PICKER_COMMAND_ID = 'mdocxConverter.exportWithStylePicker';
const INSTALL_MERMAID_CLI_COMMAND_ID = 'mdocxConverter.installMermaidCli';
const PANDOC_ONBOARDING_SHOWN_KEY = 'mdocxConverter.pandocOnboardingShown';
const CONFIGURATION_SECTION = 'mdocxConverter';
const LEGACY_CONFIGURATION_SECTION = 'paperifyMd';
const MERMAID_API_NOTICE_HOSTS_KEY = 'mdocxConverter.mermaidApiNoticeHosts';
const EXPORT_CANCELLED_MESSAGE = 'Export cancelled.';
const EXECUTABLE_PROBE_TIMEOUT_MS = 5000;

type MermaidRenderer = 'auto' | 'local' | 'api';

interface ExportSettings {
    pandocPath: string;
    mermaidCliPath: string;
    referenceDocx: string;
    referenceLanguage: ReferenceLanguageSetting;
    outputDirectory: string;
    mermaidOutputFormat: 'png' | 'svg';
    mermaidRenderer: MermaidRenderer;
    mermaidApiUrl: string;
    documentTitle: string;
    openAfterExport: boolean;
    keepIntermediateFiles: boolean;
    styleProfile: StyleProfile;
    bodyFont: string;
    bodySizePt: number | undefined;
    heading1Font: string;
    heading1SizePt: number | undefined;
    heading2Font: string;
    heading2SizePt: number | undefined;
    heading3Font: string;
    heading3SizePt: number | undefined;
    lineSpacing: number | undefined;
    marginTopMm: number | undefined;
    marginBottomMm: number | undefined;
    marginLeftMm: number | undefined;
    marginRightMm: number | undefined;
}

interface ResolvedExecutable {
    command: string;
    versionLine: string;
    useShell?: boolean;
}

interface PreparedMarkdown {
    markdownPath: string;
    tempDir?: string;
    mermaidCount: number;
}

class UserFacingError extends Error {
    constructor(message: string) {
        super(message);
        this.name = 'UserFacingError';
    }
}

/**
 * The user cancelled the export.
 *
 * A dedicated error keeps the cancellation apart from a real failure: the
 * export ends with a notice, not with an error toast.
 */
class ExportCancelledError extends UserFacingError {
    constructor() {
        super(EXPORT_CANCELLED_MESSAGE);
        this.name = 'ExportCancelledError';
    }
}

/**
 * Pandoc is missing, so the caller can offer the one-click install action
 * instead of only showing the text diagnostic.
 */
class PandocMissingError extends UserFacingError {
    constructor(message: string) {
        super(message);
        this.name = 'PandocMissingError';
    }
}

/**
 * The local Mermaid CLI is required by the current renderer but is missing,
 * so the caller can offer the one-click install action.
 */
class MermaidCliMissingError extends UserFacingError {
    constructor(message: string) {
        super(message);
        this.name = 'MermaidCliMissingError';
    }
}

/**
 * Stop the export when the user cancelled it.
 *
 * `vscode.CancellationToken` has no `throwIfCancellationRequested` — the
 * token only reports `isCancellationRequested` and `onCancellationRequested`
 * — so the check lives here.
 */
function throwIfCancellationRequested(token: CancellationToken | undefined): void {
    if (token?.isCancellationRequested) {
        throw new ExportCancelledError();
    }
}

function requireTrustedWorkspace(): boolean {
    if (vscode.workspace.isTrusted !== false) {
        return true;
    }

    void vscode.window.showErrorMessage(
        'Trust this workspace before running MD2Docx commands.'
    );
    return false;
}

/**
 * The extension context, kept at module level so the one-time Mermaid Ink
 * privacy notice can reach `globalState` without threading the context
 * through every call.
 */
let extensionContext: vscode.ExtensionContext | undefined;

export function activate(context: vscode.ExtensionContext): void {
    extensionContext = context;
    const outputChannel = vscode.window.createOutputChannel(OUTPUT_CHANNEL_NAME);
    context.subscriptions.push(outputChannel);

    const exportDisposable = vscode.commands.registerCommand(EXPORT_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath);
    });
    const exportAcademicPaperDisposable = vscode.commands.registerCommand(EXPORT_ACADEMIC_PAPER_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath, {
            styleProfile: 'academic',
            referenceLanguage: 'auto'
        });
    });
    const exportTechnicalDocumentDisposable = vscode.commands.registerCommand(EXPORT_TECHNICAL_DOCUMENT_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath, {
            styleProfile: 'technical',
            referenceLanguage: 'auto'
        });
    });
    const exportBusinessReportDisposable = vscode.commands.registerCommand(EXPORT_BUSINESS_REPORT_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath, {
            styleProfile: 'business',
            referenceLanguage: 'auto'
        });
    });
    const checkEnvironmentDisposable = vscode.commands.registerCommand(CHECK_ENVIRONMENT_COMMAND_ID, async (uri?: vscode.Uri) => {
        await checkEnvironment(uri, outputChannel, context.extensionPath);
    });
    const exportOfficialDocumentDisposable = vscode.commands.registerCommand(EXPORT_OFFICIAL_DOCUMENT_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath, {
            styleProfile: 'official',
            referenceLanguage: 'auto'
        });
    });
    const exportThesisDisposable = vscode.commands.registerCommand(EXPORT_THESIS_COMMAND_ID, async (uri?: vscode.Uri) => {
        await runExport(uri, outputChannel, context.extensionPath, {
            styleProfile: 'thesis',
            referenceLanguage: 'auto'
        });
    });
    const renderMermaidDisposable = vscode.commands.registerCommand(RENDER_MERMAID_COMMAND_ID, async () => {
        await renderMermaidToImage(outputChannel);
    });
    const installPandocDisposable = vscode.commands.registerCommand(INSTALL_PANDOC_COMMAND_ID, async () => {
        await installPandoc(outputChannel);
    });
    const exportFolderDisposable = vscode.commands.registerCommand(EXPORT_FOLDER_COMMAND_ID, async (uri?: vscode.Uri) => {
        await exportFolder(uri, outputChannel, context.extensionPath);
    });
    const exportWithStylePickerDisposable = vscode.commands.registerCommand(EXPORT_WITH_STYLE_PICKER_COMMAND_ID, async (uri?: vscode.Uri) => {
        await exportWithStylePicker(uri, outputChannel, context.extensionPath);
    });
    const installMermaidCliDisposable = vscode.commands.registerCommand(INSTALL_MERMAID_CLI_COMMAND_ID, async () => {
        await installMermaidCli(outputChannel);
    });

    context.subscriptions.push(
        exportDisposable,
        exportAcademicPaperDisposable,
        exportTechnicalDocumentDisposable,
        exportBusinessReportDisposable,
        exportOfficialDocumentDisposable,
        exportThesisDisposable,
        renderMermaidDisposable,
        checkEnvironmentDisposable,
        installPandocDisposable,
        exportFolderDisposable,
        exportWithStylePickerDisposable,
        installMermaidCliDisposable
    );

    // The onboarding prompt is for real users only: it must not appear in the
    // test host or add an unexpected notification to a test run.
    if (context.extensionMode !== vscode.ExtensionMode.Test) {
        void promptPandocOnboarding(context, outputChannel);
    }
}

export function deactivate(): void {
    // No-op.
}

async function runExport(
    uri: vscode.Uri | undefined,
    outputChannel: vscode.OutputChannel,
    extensionPath: string,
    exportOverrides?: ExportOverrides
): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const markdownUri = getMarkdownUri(uri);
    if (!markdownUri) {
        void vscode.window.showErrorMessage('Open a Markdown file or right-click a .md file to export it.');
        return;
    }

    outputChannel.clear();
    outputChannel.show(true);
    outputChannel.appendLine(`Starting export for ${markdownUri.fsPath}`);

    if (!(await confirmExportWithUnsavedChanges(markdownUri, outputChannel))) {
        outputChannel.appendLine('Export cancelled: the file has unsaved changes.');
        return;
    }

    try {
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: 'Exporting Markdown to DOCX',
                cancellable: true
            },
            async (progress, token) => {
                const outputPath = await exportMarkdownToDocx(
                    markdownUri,
                    outputChannel,
                    extensionPath,
                    exportOverrides,
                    progress,
                    token
                );

                outputChannel.appendLine(`Export completed: ${outputPath}`);
                void vscode.window.showInformationMessage(`DOCX exported successfully: ${path.basename(outputPath)}`);

                const settings = readSettings(markdownUri, exportOverrides);
                if (settings.openAfterExport) {
                    await openExportedDocx(outputPath, outputChannel);
                }
            }
        );
    } catch (error) {
        const message = getErrorMessage(error);
        // Only the error says whether this was a cancellation. A real failure
        // that happens while the token is cancelled still has to reach the
        // user with its own diagnostic.
        if (error instanceof ExportCancelledError || error instanceof ProcessCancelledError) {
            outputChannel.appendLine(EXPORT_CANCELLED_MESSAGE);
            void vscode.window.showInformationMessage(EXPORT_CANCELLED_MESSAGE);
            return;
        }

        outputChannel.appendLine(`Export failed: ${message}`);
        if (error instanceof PandocMissingError) {
            void showMessageWithAction(vscode.window.showErrorMessage, message, INSTALL_PANDOC_ACTION, INSTALL_PANDOC_COMMAND_ID);
            return;
        }
        if (error instanceof MermaidCliMissingError) {
            void showMessageWithAction(vscode.window.showErrorMessage, message, INSTALL_MERMAID_CLI_ACTION, INSTALL_MERMAID_CLI_COMMAND_ID);
            return;
        }

        void vscode.window.showErrorMessage(message);
    }
}

const SAVE_AND_EXPORT_ACTION = 'Save and Export';
const EXPORT_SAVED_VERSION_ACTION = 'Export Saved Version';
const EXPORT_SAVED_VERSIONS_ACTION = 'Export Saved Versions';
const SHOW_OUTPUT_ACTION = 'Show Output';

function findDirtyDocuments(filePaths: string[]): vscode.TextDocument[] {
    return vscode.workspace.textDocuments.filter(
        (document) => document.isDirty
            && filePaths.some((filePath) => isSameDocumentPath(document.uri.fsPath, filePath))
    );
}

async function saveDirtyDocuments(
    dirtyDocuments: vscode.TextDocument[],
    outputChannel: vscode.OutputChannel
): Promise<boolean> {
    for (const document of dirtyDocuments) {
        const saved = await document.save();
        if (!saved) {
            outputChannel.appendLine(`The file could not be saved: ${document.uri.fsPath}`);
            return false;
        }
    }
    return true;
}

/**
 * Ask how to handle a Markdown file that has unsaved editor changes.
 *
 * The export reads the file from disk, so an unsaved buffer would otherwise
 * silently export the old content. Saving first is the default; exporting the
 * saved version is still available when the user wants exactly what is on disk.
 */
async function confirmExportWithUnsavedChanges(
    markdownUri: vscode.Uri,
    outputChannel: vscode.OutputChannel
): Promise<boolean> {
    const dirtyDocument = findDirtyDocuments([markdownUri.fsPath])[0];
    if (!dirtyDocument) {
        return true;
    }

    const choice = await vscode.window.showWarningMessage(
        `${path.basename(markdownUri.fsPath)} has unsaved changes. Save them before exporting?`,
        SAVE_AND_EXPORT_ACTION,
        EXPORT_SAVED_VERSION_ACTION
    );

    if (choice === SAVE_AND_EXPORT_ACTION) {
        const saved = await saveDirtyDocuments([dirtyDocument], outputChannel);
        if (!saved) {
            outputChannel.appendLine('The file could not be saved.');
            return false;
        }
        return true;
    }

    if (choice === EXPORT_SAVED_VERSION_ACTION) {
        outputChannel.appendLine('Exporting the saved version of the file; unsaved changes are not included.');
        return true;
    }

    return false;
}

/**
 * Ask once about all open Markdown files in a batch that have unsaved edits.
 */
async function confirmFolderExportWithUnsavedChanges(
    markdownFiles: string[],
    outputChannel: vscode.OutputChannel
): Promise<boolean> {
    const dirtyDocuments = findDirtyDocuments(markdownFiles);
    if (dirtyDocuments.length === 0) {
        return true;
    }

    const choice = await vscode.window.showWarningMessage(
        `${dirtyDocuments.length} open Markdown file(s) in this folder have unsaved changes. Save them before exporting?`,
        SAVE_AND_EXPORT_ACTION,
        EXPORT_SAVED_VERSIONS_ACTION
    );

    if (choice === SAVE_AND_EXPORT_ACTION) {
        if (!(await saveDirtyDocuments(dirtyDocuments, outputChannel))) {
            return false;
        }
        return true;
    }

    if (choice === EXPORT_SAVED_VERSIONS_ACTION) {
        outputChannel.appendLine(`Exporting the saved versions of ${dirtyDocuments.length} file(s); unsaved changes are not included.`);
        return true;
    }

    return false;
}

/**
 * Run the conversion for one Markdown file and return the written DOCX path.
 *
 * Cleanup stays inside this function so the caller can run a single file or
 * iterate a folder without leaking a staging file or temp directory.
 */
async function exportMarkdownToDocx(
    markdownUri: vscode.Uri,
    outputChannel: vscode.OutputChannel,
    extensionPath: string,
    exportOverrides: ExportOverrides | undefined,
    progress: vscode.Progress<{ message?: string; increment?: number }>,
    token: CancellationToken | undefined
): Promise<string> {
    let prepared: PreparedMarkdown | undefined;
    let stagingPath: string | undefined;
    let tempDir: string | undefined;

    try {
        const settings = readSettings(markdownUri, exportOverrides);
        const outputPath = await resolveOutputPath(markdownUri, settings.outputDirectory);
        // Pandoc writes to a staging file next to the target and the
        // finished document is moved into place at the very end. A
        // cancelled or failed export therefore never leaves a partial
        // document at the path the user chose.
        stagingPath = buildStagingPath(outputPath);
        const markdownText = await fsp.readFile(markdownUri.fsPath, 'utf8');
        const resolvedLanguage = resolveReferenceLanguage(markdownText, settings.referenceLanguage);
        const referenceDocx = await resolveReferenceDocx(markdownUri, settings.referenceDocx, resolvedLanguage, settings.styleProfile, extensionPath);

        logMissingLocalImages(markdownUri.fsPath, markdownText, outputChannel);

        reportStage(progress, outputChannel, 'Preparing Markdown');

        prepared = await prepareMarkdown(
            markdownUri.fsPath,
            markdownText,
            settings,
            outputChannel,
            (completed, total) => {
                reportStage(progress, outputChannel, `Rendering Mermaid diagrams (${completed}/${total})`);
            },
            token,
            (created) => {
                tempDir = created;
            }
        );

        throwIfCancellationRequested(token);

        const pandoc = await requirePandoc(settings.pandocPath, token);
        outputChannel.appendLine(`Using Pandoc: ${pandoc.command}`);
        outputChannel.appendLine(`Pandoc version: ${pandoc.versionLine}`);

        if (referenceDocx) {
            outputChannel.appendLine(`Using reference DOCX: ${referenceDocx}`);
            outputChannel.appendLine(`Reference language mode: ${settings.referenceLanguage} -> ${resolvedLanguage}`);
        } else {
            outputChannel.appendLine('No reference DOCX found. Exporting with Pandoc defaults.');
        }

        // The title goes into the DOCX core properties, not into the
        // body — a title paragraph would fight with the template's own
        // title style.
        const documentTitle = resolveDocumentTitle(markdownText, settings.documentTitle, markdownUri.fsPath);
        outputChannel.appendLine(`Document title: ${documentTitle}`);

        reportStage(progress, outputChannel, 'Running Pandoc');

        await runPandoc({
            pandoc,
            sourceMarkdownPath: prepared.markdownPath,
            originalMarkdownPath: markdownUri.fsPath,
            outputPath: stagingPath,
            referenceDocx,
            settings,
            documentTitle,
            tempDir: prepared.tempDir,
            outputChannel,
            token
        });

        reportStage(progress, outputChannel, 'Applying styles');

        const docxStyleOverrides = buildDocxStyleOverrides({
            styleProfile: settings.styleProfile,
            bodyFont: settings.bodyFont,
            bodySizePt: settings.bodySizePt,
            heading1Font: settings.heading1Font,
            heading1SizePt: settings.heading1SizePt,
            heading2Font: settings.heading2Font,
            heading2SizePt: settings.heading2SizePt,
            heading3Font: settings.heading3Font,
            heading3SizePt: settings.heading3SizePt,
            lineSpacing: settings.lineSpacing
        });
        await applyDocxStyleOverrides(stagingPath, settings, docxStyleOverrides);
        outputChannel.appendLine(docxStyleOverrides.length > 0 || hasMarginOverrides(settings)
            ? 'Applied DOCX style overrides.'
            : 'Normalized DOCX style order.');

        await publishOutput(stagingPath, outputPath);
        stagingPath = undefined;

        return outputPath;
    } finally {
        if (stagingPath) {
            await removeQuietly(stagingPath);
        }

        if (tempDir) {
            const settings = readSettings(markdownUri, exportOverrides);
            if (!settings.keepIntermediateFiles) {
                await removeQuietly(tempDir, true);
            } else {
                outputChannel.appendLine(`Kept intermediate files in: ${tempDir}`);
            }
        }
    }
}

interface StylePickerItem extends vscode.QuickPickItem {
    profile: StyleProfile;
}

interface LanguagePickerItem extends vscode.QuickPickItem {
    referenceLanguage: ReferenceLanguageSetting;
}

const STYLE_PICKER_ITEMS: StylePickerItem[] = [
    {
        label: 'Academic Paper',
        description: 'academic',
        detail: '12 pt, 1.5 line spacing — Times New Roman / SimSun',
        profile: 'academic'
    },
    {
        label: 'Thesis (GB/T 7713)',
        description: 'thesis',
        detail: '12 pt body, 22 / 16 / 14 pt headings — Times New Roman / SimSun',
        profile: 'thesis'
    },
    {
        label: 'Technical Document',
        description: 'technical',
        detail: '11 pt, 1.35 line spacing, Consolas code — Arial / Microsoft YaHei',
        profile: 'technical'
    },
    {
        label: 'Business Report',
        description: 'business',
        detail: '11 pt, 1.5 line spacing — Arial / Microsoft YaHei',
        profile: 'business'
    },
    {
        label: 'Official Document (GB/T 9704)',
        description: 'official',
        detail: '16 pt FangSong body, fixed 29 pt line height',
        profile: 'official'
    },
    {
        label: 'Template Only',
        description: 'template',
        detail: 'Use the selected reference DOCX without style overrides',
        profile: 'template'
    }
];

const LANGUAGE_PICKER_ITEMS: LanguagePickerItem[] = [
    {
        label: 'Auto-detect',
        description: 'auto',
        detail: 'Chinese template when the Markdown is mostly Chinese, otherwise English',
        referenceLanguage: 'auto'
    },
    {
        label: 'English',
        description: 'english',
        detail: 'Use the bundled English reference DOCX',
        referenceLanguage: 'english'
    },
    {
        label: 'Chinese',
        description: 'chinese',
        detail: 'Use the bundled Chinese reference DOCX',
        referenceLanguage: 'chinese'
    }
];

/**
 * Pick a style profile and template language, then export the current file.
 *
 * The choice applies to this export only; the persisted settings stay as they
 * are. The five fixed document-type submenu commands remain the one-click path
 * for the common cases.
 */
async function exportWithStylePicker(
    uri: vscode.Uri | undefined,
    outputChannel: vscode.OutputChannel,
    extensionPath: string
): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const markdownUri = getMarkdownUri(uri);
    if (!markdownUri) {
        void vscode.window.showErrorMessage('Open a Markdown file or right-click a .md file to export it.');
        return;
    }

    const profileChoice = await vscode.window.showQuickPick(STYLE_PICKER_ITEMS, {
        placeHolder: 'Select the document style for this export'
    });
    if (!profileChoice) {
        return;
    }

    const languageChoice = await vscode.window.showQuickPick(LANGUAGE_PICKER_ITEMS, {
        placeHolder: 'Select the template language for this export'
    });
    if (!languageChoice) {
        return;
    }

    await runExport(markdownUri, outputChannel, extensionPath, {
        styleProfile: profileChoice.profile,
        referenceLanguage: languageChoice.referenceLanguage
    });
}

/**
 * Export every `.md` file under a folder, one after another.
 *
 * A file that fails does not stop the batch; the failures are logged and
 * reported in the final notification. The folder comes from the explorer
 * context menu or, when the command runs from the palette, from a folder
 * picker.
 */
async function exportFolder(
    uri: vscode.Uri | undefined,
    outputChannel: vscode.OutputChannel,
    extensionPath: string
): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    let folderPath = uri?.fsPath;
    if (!folderPath) {
        const selected = await vscode.window.showOpenDialog({
            canSelectFiles: false,
            canSelectFolders: true,
            canSelectMany: false,
            openLabel: 'Export Markdown Folder'
        });
        folderPath = selected?.[0]?.fsPath;
    }
    if (!folderPath) {
        return;
    }

    let isDirectory = false;
    try {
        isDirectory = (await fsp.stat(folderPath)).isDirectory();
    } catch {
        isDirectory = false;
    }
    if (!isDirectory) {
        void vscode.window.showErrorMessage(`Not a folder: ${folderPath}`);
        return;
    }

    const markdownFiles = await collectMarkdownFiles(folderPath);
    if (markdownFiles.length === 0) {
        void vscode.window.showInformationMessage(`No Markdown (.md) files found in ${folderPath}.`);
        return;
    }

    outputChannel.clear();
    outputChannel.show(true);
    outputChannel.appendLine(`Starting batch export of ${markdownFiles.length} Markdown file(s) from ${folderPath}`);

    if (!(await confirmFolderExportWithUnsavedChanges(markdownFiles, outputChannel))) {
        outputChannel.appendLine('Batch export cancelled: the folder contains unsaved changes.');
        return;
    }

    let succeeded = 0;
    const failures: string[] = [];
    let cancelled = false;

    try {
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: `Exporting ${markdownFiles.length} Markdown file(s) to DOCX`,
                cancellable: true
            },
            async (progress, token) => {
                for (let index = 0; index < markdownFiles.length; index += 1) {
                    throwIfCancellationRequested(token);
                    const filePath = markdownFiles[index];
                    progress.report({ message: `${index + 1}/${markdownFiles.length}: ${path.basename(filePath)}` });
                    outputChannel.appendLine(`[${index + 1}/${markdownFiles.length}] ${filePath}`);

                    try {
                        const outputPath = await exportMarkdownToDocx(
                            vscode.Uri.file(filePath),
                            outputChannel,
                            extensionPath,
                            undefined,
                            progress,
                            token
                        );
                        succeeded += 1;
                        outputChannel.appendLine(`Export completed: ${outputPath}`);
                    } catch (error) {
                        if (error instanceof ExportCancelledError || error instanceof ProcessCancelledError) {
                            throw error;
                        }
                        const message = getErrorMessage(error);
                        failures.push(`${filePath}: ${message}`);
                        outputChannel.appendLine(`Export failed for ${filePath}: ${message}`);
                    }
                }
            }
        );
    } catch (error) {
        if (error instanceof ExportCancelledError || error instanceof ProcessCancelledError) {
            cancelled = true;
        } else {
            const message = getErrorMessage(error);
            failures.push(message);
            outputChannel.appendLine(`Batch export failed: ${message}`);
        }
    }

    if (cancelled) {
        void vscode.window.showInformationMessage(`Batch export cancelled. Exported ${succeeded} of ${markdownFiles.length} file(s).`);
        return;
    }

    if (failures.length === 0) {
        void vscode.window.showInformationMessage(`Exported ${succeeded} DOCX file(s).`);
    } else {
        void showBatchFailureSummaryWithOutputAction(
            `Exported ${succeeded} of ${markdownFiles.length} file(s); ${failures.length} failed. See the output panel for details.`,
            outputChannel
        );
    }
}

async function showBatchFailureSummaryWithOutputAction(
    message: string,
    outputChannel: vscode.OutputChannel
): Promise<void> {
    const choice = await vscode.window.showWarningMessage(message, SHOW_OUTPUT_ACTION);
    if (choice === SHOW_OUTPUT_ACTION) {
        outputChannel.show(true);
    }
}

/**
 * The path pandoc writes to before the finished document is moved into place.
 *
 * The staging file lives next to the target so that moving it is a rename
 * inside one directory — an atomic operation that never leaves a half-written
 * document at the path the user chose.
 */
function buildStagingPath(outputPath: string): string {
    const directory = path.dirname(outputPath);
    const extension = path.extname(outputPath);
    const stem = path.basename(outputPath, extension);
    return path.join(directory, `.${stem}.mdocx-${randomUUID()}${extension}`);
}

/**
 * Move the finished document to the path the user chose.
 */
async function publishOutput(stagingPath: string, outputPath: string): Promise<void> {
    try {
        await fsp.rename(stagingPath, outputPath);
    } catch (error) {
        const code = (error as NodeJS.ErrnoException).code;
        if (code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') {
            throw new UserFacingError('The DOCX file could not be written. Close the target DOCX in Word and try again.');
        }

        throw new UserFacingError(`The DOCX file could not be written to ${outputPath}: ${getErrorMessage(error)}`);
    }
}

/**
 * Delete a file or a directory without letting the failure escape.
 *
 * The cleanup runs after the export has already reported its outcome, so a
 * locked file must not turn a successful export into a failed command.
 */
async function removeQuietly(target: string, recursive = false): Promise<void> {
    try {
        await fsp.rm(target, { recursive, force: true, maxRetries: 3, retryDelay: 100 });
    } catch {
        // The file is locked or already gone — neither is worth an error.
    }
}

/**
 * Announce a stage of the export.
 *
 * The notification carries the stage for the user, the output panel carries
 * it for the log — the panel is where the export leaves a trail.
 */
function reportStage(
    progress: vscode.Progress<{ message?: string; increment?: number }>,
    outputChannel: vscode.OutputChannel,
    message: string
): void {
    progress.report({ message });
    outputChannel.appendLine(message);
}

interface ExportOverrides {
    styleProfile?: StyleProfile;
    referenceLanguage?: ReferenceLanguageSetting;
}

async function checkEnvironment(uri: vscode.Uri | undefined, outputChannel: vscode.OutputChannel, extensionPath: string): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const markdownUri = getMarkdownUri(uri) ?? vscode.Uri.file(vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? process.cwd());
    const settings = readSettings(markdownUri);

    outputChannel.clear();
    outputChannel.show(true);
    outputChannel.appendLine('Checking mdocx-converter export environment...');

    const pandoc = await resolvePandoc(settings.pandocPath);
    if (pandoc) {
        outputChannel.appendLine(`OK Pandoc: ${pandoc.command}`);
        outputChannel.appendLine(`   ${pandoc.versionLine}`);
    } else {
        outputChannel.appendLine('MISSING Pandoc');
        outputChannel.appendLine(`   ${getPandocInstallHelp()}`);
    }

    const mermaid = await resolveMermaidCli(settings.mermaidCliPath, markdownUri.fsPath);
    if (mermaid) {
        outputChannel.appendLine(`OK Mermaid CLI: ${mermaid.command}`);
        outputChannel.appendLine(`   ${mermaid.versionLine}`);
    } else {
        outputChannel.appendLine('MISSING Mermaid CLI');
        outputChannel.appendLine('   Required only for ```mermaid code fences. Install with: npm install -g @mermaid-js/mermaid-cli');
        outputChannel.appendLine('   Or set mdocxConverter.mermaidCliPath.');
    }

    outputChannel.appendLine(`Mermaid renderer: ${settings.mermaidRenderer}`);

    // The API is only a fallback when the renderer allows it — the 'local'
    // renderer never talks to the network.
    let apiReachable: boolean | undefined;
    if (settings.mermaidRenderer !== 'local') {
        apiReachable = await checkMermaidApiReachable(settings.mermaidApiUrl);
        outputChannel.appendLine(apiReachable
            ? `OK Mermaid Ink API: ${settings.mermaidApiUrl}`
            : `UNREACHABLE Mermaid Ink API: ${settings.mermaidApiUrl}`);
    }

    outputChannel.appendLine(`Bundled templates: ${countBundledTemplates(extensionPath)}`);
    outputChannel.appendLine(`Active style profile: ${settings.styleProfile}`);

    if (!pandoc) {
        void showMessageWithAction(
            vscode.window.showWarningMessage,
            'Pandoc is missing. Install Pandoc before exporting DOCX files.',
            INSTALL_PANDOC_ACTION,
            INSTALL_PANDOC_COMMAND_ID
        );
    }

    // Which Mermaid path has to work depends on the renderer.
    const mermaidUsable = settings.mermaidRenderer === 'local'
        ? Boolean(mermaid)
        : settings.mermaidRenderer === 'api'
            ? apiReachable === true
            : Boolean(mermaid) || apiReachable === true;

    if (mermaidUsable) {
        if (pandoc) {
            void vscode.window.showInformationMessage('mdocx-converter export environment looks ready.');
        }
        return;
    }

    // Everything that is wrong is reported at once — the user should not have
    // to run the check again to learn about the second problem.
    const problems: string[] = [];
    if (!pandoc) {
        problems.push('Pandoc is missing. Install Pandoc before exporting DOCX files.');
    }

    if (settings.mermaidRenderer === 'local') {
        problems.push('The Mermaid CLI is missing and the renderer is set to "local", so Mermaid diagrams will not export until mmdc is installed.');
    } else if (settings.mermaidRenderer === 'api') {
        problems.push(`The Mermaid Ink API is not reachable (${settings.mermaidApiUrl}), so Mermaid diagrams will not export.`);
    } else {
        problems.push(`Neither the Mermaid CLI nor the Mermaid Ink API (${settings.mermaidApiUrl}) is available, so Mermaid diagrams will not export.`);
    }

    const problemsMessage = problems.join(' ');
    if (!pandoc) {
        void showMessageWithAction(
            vscode.window.showWarningMessage,
            problemsMessage,
            INSTALL_PANDOC_ACTION,
            INSTALL_PANDOC_COMMAND_ID
        );
    } else if (!mermaid && settings.mermaidRenderer !== 'api') {
        void showMessageWithAction(
            vscode.window.showWarningMessage,
            problemsMessage,
            INSTALL_MERMAID_CLI_ACTION,
            INSTALL_MERMAID_CLI_COMMAND_ID
        );
    } else {
        void vscode.window.showWarningMessage(problemsMessage);
    }
}

/**
 * Probe the Mermaid Ink API with a trivial diagram.
 *
 * A broken URL, a host that does not resolve, a service that is down and a
 * service that answers with something other than a diagram all mean the same
 * thing to the user: the API cannot be used right now.
 */
async function checkMermaidApiReachable(apiUrl: string): Promise<boolean> {
    try {
        const validatedUrl = validateMermaidApiUrl(apiUrl);
        const image = await renderMermaidViaInk('graph TD; A-->B', { apiUrl: validatedUrl, timeoutMs: 10000 });
        // A service that answers with anything but a diagram would turn every
        // diagram into a code block.
        return isPngImage(image);
    } catch {
        return false;
    }
}

function countBundledTemplates(extensionPath: string): number {
    const templateDir = path.join(extensionPath, 'multi-templates');
    if (!fs.existsSync(templateDir)) {
        return 0;
    }

    return fs.readdirSync(templateDir).filter((name) => name.endsWith('.docx')).length;
}

function getMarkdownUri(uri?: vscode.Uri): vscode.Uri | undefined {
    if (uri?.fsPath.toLowerCase().endsWith('.md')) {
        return uri;
    }

    const activeDocument = vscode.window.activeTextEditor?.document;
    if (activeDocument && activeDocument.uri.fsPath.toLowerCase().endsWith('.md')) {
        return activeDocument.uri;
    }

    return undefined;
}

function readSettings(markdownUri: vscode.Uri, exportOverrides?: ExportOverrides): ExportSettings {
    const config = vscode.workspace.getConfiguration(CONFIGURATION_SECTION, markdownUri);
    const legacyConfig = vscode.workspace.getConfiguration(LEGACY_CONFIGURATION_SECTION, markdownUri);
    return {
        pandocPath: readConfigValue(config, legacyConfig, 'pandocPath', 'pandoc').trim() || 'pandoc',
        mermaidCliPath: readConfigValue(config, legacyConfig, 'mermaidCliPath', 'mmdc').trim() || 'mmdc',
        referenceDocx: readConfigValue(config, legacyConfig, 'referenceDocx', '').trim(),
        referenceLanguage: exportOverrides?.referenceLanguage ?? normalizeReferenceLanguageSetting(readConfigValue(config, legacyConfig, 'referenceLanguage', 'auto')),
        outputDirectory: readConfigValue(config, legacyConfig, 'outputDirectory', '').trim(),
        mermaidOutputFormat: normalizeMermaidOutputFormat(readConfigValue(config, legacyConfig, 'mermaidOutputFormat', 'png')),
        mermaidRenderer: readConfigValue<MermaidRenderer>(config, legacyConfig, 'mermaidRenderer', 'auto'),
        mermaidApiUrl: readConfigValue(config, legacyConfig, 'mermaidApiUrl', 'https://mermaid.ink').trim() || 'https://mermaid.ink',
        documentTitle: readConfigValue(config, legacyConfig, 'documentTitle', '').trim(),
        openAfterExport: readConfigValue(config, legacyConfig, 'openAfterExport', false),
        keepIntermediateFiles: readConfigValue(config, legacyConfig, 'keepIntermediateFiles', false),
        styleProfile: exportOverrides?.styleProfile ?? normalizeStyleProfile(readConfigValue(config, legacyConfig, 'styleProfile', 'template')),
        bodyFont: readConfigValue(config, legacyConfig, 'bodyFont', '').trim(),
        bodySizePt: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'bodySizePt', undefined), 1, 96),
        heading1Font: readConfigValue(config, legacyConfig, 'heading1Font', '').trim(),
        heading1SizePt: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'heading1SizePt', undefined), 1, 96),
        heading2Font: readConfigValue(config, legacyConfig, 'heading2Font', '').trim(),
        heading2SizePt: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'heading2SizePt', undefined), 1, 96),
        heading3Font: readConfigValue(config, legacyConfig, 'heading3Font', '').trim(),
        heading3SizePt: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'heading3SizePt', undefined), 1, 96),
        lineSpacing: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'lineSpacing', undefined), 0.5, 4),
        marginTopMm: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'marginTopMm', undefined), 1, 50),
        marginBottomMm: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'marginBottomMm', undefined), 1, 50),
        marginLeftMm: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'marginLeftMm', undefined), 1, 50),
        marginRightMm: normalizeNumericOverride(readConfigValue<number | undefined>(config, legacyConfig, 'marginRightMm', undefined), 1, 50)
    };
}

function readConfigValue<T>(
    config: vscode.WorkspaceConfiguration,
    legacyConfig: vscode.WorkspaceConfiguration,
    key: string,
    defaultValue: T
): T {
    const inspected = config.inspect<T>(key);
    const hasNewValue = inspected?.workspaceFolderValue !== undefined
        || inspected?.workspaceValue !== undefined
        || inspected?.globalValue !== undefined;
    if (hasNewValue) {
        return config.get<T>(key, defaultValue);
    }

    return legacyConfig.get<T>(key, defaultValue);
}

async function resolveOutputPath(markdownUri: vscode.Uri, configuredOutputDirectory: string): Promise<string> {
    const markdownDir = path.dirname(markdownUri.fsPath);
    const markdownStem = path.parse(markdownUri.fsPath).name;

    let targetDir = markdownDir;
    if (configuredOutputDirectory) {
        targetDir = path.isAbsolute(configuredOutputDirectory)
            ? configuredOutputDirectory
            : path.resolve(markdownDir, configuredOutputDirectory);
    }

    await fsp.mkdir(targetDir, { recursive: true });
    return path.join(targetDir, `${markdownStem}.docx`);
}

async function resolveReferenceDocx(
    markdownUri: vscode.Uri,
    configuredReferenceDocx: string,
    referenceLanguage: ReferenceLanguage,
    styleProfile: StyleProfile,
    extensionPath: string
): Promise<string | undefined> {
    const markdownDir = path.dirname(markdownUri.fsPath);
    const workspaceFolder = vscode.workspace.getWorkspaceFolder(markdownUri)?.uri.fsPath;

    if (configuredReferenceDocx) {
        const candidates = [
            configuredReferenceDocx,
            path.resolve(markdownDir, configuredReferenceDocx),
            workspaceFolder ? path.resolve(workspaceFolder, configuredReferenceDocx) : undefined
        ].filter((candidate): candidate is string => Boolean(candidate));

        for (const candidate of candidates) {
            if (await exists(candidate)) {
                return candidate;
            }
        }

        throw new UserFacingError(`Configured reference DOCX was not found: ${configuredReferenceDocx}`);
    }

    const localReferenceDocx = path.join(markdownDir, 'reference.docx');
    if (await exists(localReferenceDocx)) {
        return localReferenceDocx;
    }

    const bundledReferenceDocxCandidates = getBundledReferenceDocxCandidates(extensionPath, referenceLanguage, styleProfile);
    for (const bundledReferenceDocx of bundledReferenceDocxCandidates) {
        if (await exists(bundledReferenceDocx)) {
            return bundledReferenceDocx;
        }
    }

    throw new UserFacingError(`Bundled ${referenceLanguage} reference DOCX was not found: ${bundledReferenceDocxCandidates.join(', ')}`);
}

/**
 * Tell the user once that diagram content leaves the machine.
 *
 * The Mermaid Ink API fallback sends the diagram source to a remote service,
 * so the export discloses it once per destination origin, not once per
 * diagram. The announced origins live in `globalState` so they survive a
 * reload.
 *
 * The notice comes before the first request: the content has to be on its way
 * only after the user has been told where it goes. The promise is kept, so
 * that diagrams rendered in parallel show the notice once and not once per
 * diagram.
 */
const mermaidApiNotices = new Map<string, Promise<void>>();
const announcedMermaidHosts = new Set<string>();

function notifyMermaidApiFallback(host: string): Promise<void> {
    const normalizedHost = new URL(host).origin;
    let notice = mermaidApiNotices.get(normalizedHost);
    if (!notice) {
        notice = showMermaidApiNotice(normalizedHost).finally(() => {
            mermaidApiNotices.delete(normalizedHost);
        });
        mermaidApiNotices.set(normalizedHost, notice);
    }

    return notice;
}

async function showMermaidApiNotice(host: string): Promise<void> {
    const state = extensionContext?.globalState;
    if (!state) {
        return;
    }

    if (announcedMermaidHosts.size === 0) {
        const stored = state.get<Record<string, boolean>>(MERMAID_API_NOTICE_HOSTS_KEY, {});
        for (const [storedHost, announced] of Object.entries(stored)) {
            if (announced) {
                announcedMermaidHosts.add(storedHost);
            }
        }
    }

    if (announcedMermaidHosts.has(host)) {
        return;
    }

    announcedMermaidHosts.add(host);
    await state.update(
        MERMAID_API_NOTICE_HOSTS_KEY,
        Object.fromEntries([...announcedMermaidHosts].map((announcedHost) => [announcedHost, true]))
    );

    const openSettingsLabel = 'Open Settings';
    const choice = await vscode.window.showInformationMessage(
        `Mermaid diagrams will be rendered by the Mermaid Ink API. The diagram content is sent to ${host}.`,
        openSettingsLabel
    );

    if (choice === openSettingsLabel) {
        await vscode.commands.executeCommand(
            'workbench.action.openSettings',
            'mdocxConverter.mermaidRenderer'
        );
    }
}

/**
 * Render the Mermaid diagram under the cursor and insert the image.
 *
 * The selection wins over the block under the cursor: a user who selected
 * something means it. The image is written next to the Markdown file and
 * referenced with a relative path, so the document stays portable.
 */
async function renderMermaidToImage(outputChannel: vscode.OutputChannel): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const editor = vscode.window.activeTextEditor;
    if (!editor) {
        void vscode.window.showErrorMessage('Open a Markdown file to render a Mermaid diagram.');
        return;
    }

    const document = editor.document;
    const selection = editor.selection;
    let code: string;
    let insertRange: vscode.Range;

    if (!selection.isEmpty) {
        code = document.getText(selection);
        insertRange = new vscode.Range(selection.end, selection.end);
    } else {
        const block = findMermaidBlockAtPosition(document.getText(), document.offsetAt(selection.active));
        if (!block) {
            void vscode.window.showErrorMessage('Select a Mermaid code block or place the cursor inside one.');
            return;
        }
        code = block.code;
        insertRange = new vscode.Range(document.positionAt(block.end), document.positionAt(block.end));
    }

    try {
        const settings = readSettings(document.uri);

        // The renderer has to be settled before the file name: the Mermaid Ink
        // API only ever returns PNG bytes, so an API render has to carry the
        // `.png` extension even when the local renderer is configured for SVG.
        let localMermaid: ResolvedExecutable | undefined;
        if (settings.mermaidRenderer !== 'api') {
            localMermaid = await resolveMermaidCli(settings.mermaidCliPath, document.uri.fsPath);
            if (!localMermaid && settings.mermaidRenderer === 'local') {
                throw new MermaidCliMissingError(
                    'Mermaid CLI was not found. Install with "npm install -g @mermaid-js/mermaid-cli" or set mdocxConverter.mermaidCliPath.'
                );
            }
        }

        const extension = localMermaid ? settings.mermaidOutputFormat : 'png';
        const outputDirectory = path.join(path.dirname(document.uri.fsPath), 'mermaid-images');
        await fsp.mkdir(outputDirectory, { recursive: true });

        const fileName = createMermaidFileName(new Date(), extension);
        const outputPath = path.join(outputDirectory, fileName);

        await renderDiagramToFile(code, outputPath, settings, outputChannel, localMermaid);

        const relativePath = `mermaid-images/${fileName}`;
        const insertText = `\n![Mermaid Diagram](${relativePath})\n`;
        // The offset of the insertion point, taken before the edit: after it
        // the text behind the insertion has moved.
        const insertOffset = document.offsetAt(insertRange.start);
        const applied = await editor.edit((builder) => {
            builder.insert(insertRange.start, insertText);
        });

        if (!applied) {
            throw new Error('The editor rejected the change.');
        }

        // The cursor belongs after the image, not in front of it.
        const endPosition = editor.document.positionAt(insertOffset + insertText.length);
        editor.selection = new vscode.Selection(endPosition, endPosition);

        outputChannel.appendLine(`Mermaid diagram rendered: ${outputPath}`);
        void vscode.window.showInformationMessage(`Mermaid diagram rendered: ${fileName}`);
    } catch (error) {
        const message = error instanceof Error ? error.message : `Mermaid render failed: ${String(error)}`;
        outputChannel.appendLine(`Mermaid render failed: ${message}`);
        if (error instanceof MermaidCliMissingError) {
            void showMessageWithAction(
                vscode.window.showErrorMessage,
                message,
                INSTALL_MERMAID_CLI_ACTION,
                INSTALL_MERMAID_CLI_COMMAND_ID
            );
            return;
        }
        void vscode.window.showErrorMessage(message);
    }
}

/**
 * Render one diagram into `outputPath`.
 *
 * The function either succeeds or throws — it never reports a failure by
 * returning nothing, because the caller asked for an image.
 */
async function renderDiagramToFile(
    code: string,
    outputPath: string,
    settings: ExportSettings,
    outputChannel: vscode.OutputChannel,
    localMermaid?: ResolvedExecutable
): Promise<void> {
    if (localMermaid) {
        const inputPath = `${outputPath}.mmd`;
        await fsp.writeFile(inputPath, code.trim(), 'utf8');
        try {
            await runExecutable(localMermaid.command, ['-i', inputPath, '-o', outputPath, '-b', 'transparent'], {
                shell: localMermaid.useShell,
                cwd: path.dirname(outputPath)
            });
        } finally {
            await fsp.rm(inputPath, { force: true });
        }

        if (!(await exists(outputPath))) {
            throw new Error(`Mermaid CLI did not write ${path.basename(outputPath)}`);
        }
        return;
    }

    if (settings.mermaidRenderer !== 'api') {
        outputChannel.appendLine('Mermaid CLI unavailable, falling back to the Mermaid Ink API.');
    }

    // A malformed API URL is a configuration error, not a diagram error.
    const apiUrl = validateMermaidApiUrl(settings.mermaidApiUrl);
    // The diagram source is about to leave the machine — say so first.
    await notifyMermaidApiFallback(apiUrl);
    const image = await renderMermaidWithRetry(code, { apiUrl });
    await fsp.writeFile(outputPath, image);
    outputChannel.appendLine(`Mermaid Ink API fallback used — diagram content was sent to ${apiUrl}`);
}

async function prepareMarkdown(
    markdownPath: string,
    markdownText: string,
    settings: ExportSettings,
    outputChannel: vscode.OutputChannel,
    onProgress?: (completed: number, total: number) => void,
    token?: CancellationToken,
    onTempDirCreated?: (tempDir: string) => void
): Promise<PreparedMarkdown> {
    const blocks = parseMermaidBlocks(markdownText);
    if (blocks.length === 0) {
        outputChannel.appendLine('No Mermaid blocks found.');
        return {
            markdownPath,
            mermaidCount: 0
        };
    }

    const tempDir = await fsp.mkdtemp(path.join(os.tmpdir(), 'mdocx-converter-'));
    // The caller has to know about the directory right away: a cancelled
    // export throws out of this function, and the directory would otherwise
    // stay on disk with nobody left to clean it up.
    onTempDirCreated?.(tempDir);
    const assetsDir = path.join(tempDir, 'mermaid-assets');
    await fsp.mkdir(assetsDir, { recursive: true });

    // The same caps the Dify plugin applies: at most 50 diagrams and 32 MB of
    // rendered image data. Diagrams beyond either cap stay as code blocks.
    const renderBudget = new MermaidRenderBudget();
    const skippedForCount = Math.max(0, blocks.length - renderBudget.maxDiagrams);
    if (skippedForCount > 0) {
        outputChannel.appendLine(
            `${skippedForCount} Mermaid diagram(s) skipped because the document exceeds the ${renderBudget.maxDiagrams}-diagram limit.`
        );
    }

    let localMermaid: ResolvedExecutable | undefined;
    if (settings.mermaidRenderer !== 'api') {
        localMermaid = await resolveMermaidCli(settings.mermaidCliPath, markdownPath, token);
        if (localMermaid) {
            outputChannel.appendLine(`Using Mermaid CLI: ${localMermaid.command}`);
            outputChannel.appendLine(`Mermaid CLI version: ${localMermaid.versionLine}`);
        }
    }

    if (!localMermaid && settings.mermaidRenderer === 'local') {
        throw new MermaidCliMissingError(
            'Mermaid CLI was not found, but this Markdown file contains mermaid code fences. Install with "npm install -g @mermaid-js/mermaid-cli" or set mdocxConverter.mermaidCliPath.'
        );
    }

    if (!localMermaid && settings.mermaidRenderer === 'auto') {
        outputChannel.appendLine('Mermaid CLI unavailable, falling back to the Mermaid Ink API.');
    }

    // The budget is shared by every diagram in this export, not per diagram.
    const deadline = Date.now() + MERMAID_TOTAL_BUDGET_MS;

    // A malformed API URL is a configuration error, not a diagram error —
    // fail the export with a clear message instead of retrying a bad URL.
    const apiUrl = settings.mermaidRenderer === 'local'
        ? undefined
        : validateMermaidApiUrl(settings.mermaidApiUrl);

    // Without the local CLI the diagram source goes to the Mermaid Ink API.
    // The user is told about it right before the first request.
    let usedApiFallback = false;
    let completed = 0;

    // The request to the Mermaid Ink service is aborted when the export is
    // cancelled — the diagram source must not keep travelling.
    const abortController = new AbortController();
    const cancellation = token?.onCancellationRequested(() => abortController.abort());

    let rendered: { fileName: string; succeeded: boolean; }[];
    const worker = async (block: MermaidBlock, index: number) => {
        try {
            throwIfCancellationRequested(token);

            const fileName = `diagram-${index + 1}.${settings.mermaidOutputFormat}`;
            if (!renderBudget.allowsDiagram(index)) {
                return { fileName, succeeded: false };
            }

            if (localMermaid) {
                const inputPath = path.join(assetsDir, `diagram-${index + 1}.mmd`);
                const outputPath = path.join(assetsDir, fileName);
                await fsp.writeFile(inputPath, block.code.trim(), 'utf8');
                try {
                    await runExecutable(
                        localMermaid.command,
                        ['-i', inputPath, '-o', outputPath, '-b', 'transparent'],
                        { shell: localMermaid.useShell, cwd: path.dirname(markdownPath), token }
                    );
                    if (!(await exists(outputPath))) {
                        throw new Error(`Mermaid CLI did not write ${fileName}`);
                    }
                    if (!renderBudget.reserve((await fsp.stat(outputPath)).size)) {
                        await fsp.rm(outputPath, { force: true });
                        outputChannel.appendLine(renderBudgetExceededMessage(index, renderBudget));
                        return { fileName, succeeded: false };
                    }
                    return { fileName, succeeded: true };
                } catch (error) {
                    outputChannel.appendLine(`Mermaid CLI failed for diagram ${index + 1}: ${getErrorMessage(error)}`);
                    // A CLI that was stopped because the user cancelled must
                    // not fall through to the API fallback.
                    if (error instanceof ProcessCancelledError) {
                        throw new ExportCancelledError();
                    }
                    throwIfCancellationRequested(token);
                    if (settings.mermaidRenderer === 'local') {
                        throw error;
                    }
                }
            }

            const remainingMs = deadline - Date.now();
            if (apiUrl && remainingMs > 0) {
                // The Mermaid Ink client only ever returns PNG bytes, so the file
                // has to carry the `.png` extension even when the local renderer
                // is configured for SVG.
                const apiFileName = `diagram-${index + 1}.png`;
                const outputPath = path.join(assetsDir, apiFileName);
                try {
                    // The diagram source is about to leave the machine — say
                    // so first. The local CLI can still fail for a single
                    // diagram, and then the API takes over.
                    await notifyMermaidApiFallback(apiUrl);
                    const image = await renderMermaidWithRetry(block.code, {
                        apiUrl,
                        totalBudgetMs: remainingMs,
                        signal: abortController.signal
                    });
                    await fsp.writeFile(outputPath, image);
                    if (!renderBudget.reserve(image.length)) {
                        await fsp.rm(outputPath, { force: true });
                        outputChannel.appendLine(renderBudgetExceededMessage(index, renderBudget));
                        return { fileName: apiFileName, succeeded: false };
                    }
                    usedApiFallback = true;
                    return { fileName: apiFileName, succeeded: true };
                } catch (error) {
                    outputChannel.appendLine(`Mermaid Ink API failed for diagram ${index + 1}: ${getErrorMessage(error)}`);
                    // A request that was aborted belongs to the cancellation,
                    // not to the diagram.
                    throwIfCancellationRequested(token);
                }
            }

            return { fileName, succeeded: false };
        } finally {
            // Every diagram advances the counter — the successful ones and the
            // failed ones alike. A path that forgot to advance would leave the
            // progress bar stuck below the total.
            completed += 1;
            onProgress?.(completed, blocks.length);
        }
    };

    try {
        rendered = await mapWithConcurrency(blocks, 4, worker);
    } finally {
        cancellation?.dispose();
    }

    let processedMarkdown = '';
    let lastIndex = 0;

    blocks.forEach((block, index) => {
        processedMarkdown += markdownText.slice(lastIndex, block.start);
        const result = rendered[index];
        processedMarkdown = ensureTrailingBlankLine(processedMarkdown);
        if (result.succeeded) {
            const relativeDiagramPath = `./mermaid-assets/${result.fileName}`.replace(/\\/g, '/');
            processedMarkdown += `![Mermaid Diagram ${index + 1}](${relativeDiagramPath})\n\n`;
        } else {
            processedMarkdown += '```mermaid\n' + block.code + '\n```\n\n';
        }
        lastIndex = block.end;
    });

    processedMarkdown += markdownText.slice(lastIndex);

    const preparedMarkdownPath = path.join(tempDir, path.basename(markdownPath));
    await fsp.writeFile(preparedMarkdownPath, processedMarkdown, 'utf8');

    const failedCount = rendered.filter((item) => !item.succeeded).length;
    if (failedCount > 0) {
        outputChannel.appendLine(`${failedCount} of ${blocks.length} Mermaid diagrams could not be rendered and were kept as code blocks.`);
    }

    if (usedApiFallback && apiUrl) {
        outputChannel.appendLine(`Mermaid Ink API fallback used — diagram content was sent to ${apiUrl}`);
    }

    return {
        markdownPath: preparedMarkdownPath,
        tempDir,
        mermaidCount: blocks.length
    };
}

function renderBudgetExceededMessage(index: number, budget: MermaidRenderBudget): string {
    return `Mermaid diagram ${index + 1} skipped: the rendered image exceeds the ${budget.maxTotalBytes / (1024 * 1024)}MB total limit.`;
}

function ensureTrailingBlankLine(markdownText: string): string {
    if (markdownText.length === 0 || /\n\s*\n$/.test(markdownText)) {
        return markdownText;
    }

    if (/\n$/.test(markdownText)) {
        return `${markdownText}\n`;
    }

    return `${markdownText}\n\n`;
}

async function requirePandoc(
    configuredPath: string,
    token?: CancellationToken
): Promise<ResolvedExecutable> {
    const pandoc = await resolvePandoc(configuredPath, token);
    if (!pandoc) {
        throw new PandocMissingError(`Pandoc was not found. ${getPandocInstallHelp()}`);
    }
    return pandoc;
}

const INSTALL_PANDOC_ACTION = 'Install Pandoc';
const INSTALL_MERMAID_CLI_ACTION = 'Install Mermaid CLI';

/**
 * Show a missing-dependency message with a one-click install action.
 *
 * The message is awaited because the notification's button answer arrives as
 * the promise result; the callers do not wait for the install itself.
 */
async function showMessageWithAction(
    show: (message: string, ...items: string[]) => Thenable<string | undefined>,
    message: string,
    actionLabel: string,
    commandId: string
): Promise<void> {
    const choice = await show(message, actionLabel);
    if (choice === actionLabel) {
        await vscode.commands.executeCommand(commandId);
    }
}

/**
 * On first activation, point a user without Pandoc at the one-click install
 * instead of letting the first export fail. Shown at most once.
 */
async function promptPandocOnboarding(
    context: vscode.ExtensionContext,
    outputChannel: vscode.OutputChannel
): Promise<void> {
    if (context.globalState.get<boolean>(PANDOC_ONBOARDING_SHOWN_KEY, false)) {
        return;
    }

    // Only ask in a trusted workspace: the export commands are disabled in an
    // untrusted one, so the prompt would be noise.
    if (vscode.workspace.isTrusted === false) {
        return;
    }

    const scopeUri = vscode.Uri.file(vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? process.cwd());
    const settings = readSettings(scopeUri);

    try {
        const pandoc = await resolvePandoc(settings.pandocPath);
        await context.globalState.update(PANDOC_ONBOARDING_SHOWN_KEY, true);
        if (pandoc) {
            return;
        }
    } catch {
        // A probe that failed unexpectedly must not block activation.
        return;
    }

    const checkLabel = 'Check Export Environment';
    const choice = await vscode.window.showInformationMessage(
        'MD2Docx Converter needs Pandoc to export DOCX files. Install it now?',
        INSTALL_PANDOC_ACTION,
        checkLabel
    );

    if (choice === INSTALL_PANDOC_ACTION) {
        await vscode.commands.executeCommand(INSTALL_PANDOC_COMMAND_ID);
    } else if (choice === checkLabel) {
        await vscode.commands.executeCommand(CHECK_ENVIRONMENT_COMMAND_ID);
    }

    outputChannel.appendLine('Pandoc onboarding prompt shown.');
}

/**
 * The pieces of the install commands a test can replace.
 *
 * The real runtime calls winget/brew/npm and opens a terminal; the tests pass
 * fakes so the command logic is covered without installing anything.
 */
export interface InstallCommandRuntime {
    platform: NodeJS.Platform;
    resolvePandoc: (configuredPath: string) => Promise<ResolvedExecutable | undefined>;
    resolveMermaidCli: (configuredPath: string, markdownPath: string) => Promise<ResolvedExecutable | undefined>;
    resolveExecutable: (candidates: string[], versionArgs: string[]) => Promise<ResolvedExecutable | undefined>;
    runCommand: (
        command: string,
        args: string[],
        options: { shell?: boolean; token?: CancellationToken }
    ) => Promise<{ stdout: string; stderr: string }>;
    createTerminal: (name: string) => { show(): void; sendText(text: string, addNewline?: boolean): void };
    isCancelled: (error: unknown) => boolean;
}

const defaultInstallRuntime: InstallCommandRuntime = {
    platform: process.platform,
    resolvePandoc: (configuredPath) => resolvePandoc(configuredPath),
    resolveMermaidCli: (configuredPath, markdownPath) => resolveMermaidCli(configuredPath, markdownPath),
    resolveExecutable: (candidates, versionArgs) => resolveExecutable(candidates, versionArgs),
    runCommand: (command, args, options) => runExecutable(command, args, options),
    createTerminal: (name) => vscode.window.createTerminal(name),
    isCancelled: (error) => error instanceof ProcessCancelledError
};

/**
 * Install Pandoc with the platform package manager.
 *
 * Windows (winget) and macOS (Homebrew) run unattended inside the progress
 * notification. The Linux package managers need `sudo`, so their command is
 * sent to an integrated terminal where the password prompt can be answered.
 */
export async function installPandoc(
    outputChannel: vscode.OutputChannel,
    runtime: InstallCommandRuntime = defaultInstallRuntime
): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const scopeUri = vscode.Uri.file(vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? process.cwd());
    const settings = readSettings(scopeUri);

    const existing = await runtime.resolvePandoc(settings.pandocPath);
    if (existing) {
        void vscode.window.showInformationMessage(`Pandoc is already installed: ${existing.versionLine}`);
        return;
    }

    const installers = getPandocInstallers(runtime.platform);
    let installer: typeof installers[number] | undefined;
    let installerCommand: ResolvedExecutable | undefined;
    for (const candidate of installers) {
        const resolved = await runtime.resolveExecutable(candidate.commandCandidates, ['--version']);
        if (resolved) {
            installer = candidate;
            installerCommand = resolved;
            break;
        }
    }

    if (!installer || !installerCommand) {
        await showManualPandocInstallHelp(outputChannel);
        return;
    }

    const chosenInstaller = installer;
    const chosenCommand = installerCommand;

    if (chosenInstaller.interactive) {
        const terminal = runtime.createTerminal('Install Pandoc');
        terminal.show();
        terminal.sendText(buildTerminalInstallCommand(chosenInstaller, chosenCommand.command), true);
        outputChannel.appendLine(`Installing Pandoc in the terminal: ${chosenInstaller.displayCommand}`);
        void vscode.window.showInformationMessage(
            'Pandoc installation started in the terminal. Run "Check Export Environment" when it finishes.'
        );
        return;
    }

    outputChannel.appendLine(`Installing Pandoc with ${chosenInstaller.manager}: ${chosenInstaller.displayCommand}`);
    try {
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: 'Installing Pandoc',
                cancellable: true
            },
            async (progress, token) => {
                progress.report({ message: chosenInstaller.displayCommand });
                const result = await runtime.runCommand(chosenCommand.command, chosenInstaller.args, {
                    shell: chosenCommand.useShell,
                    token
                });
                if (result.stdout.trim()) {
                    outputChannel.appendLine(result.stdout.trim());
                }
                if (result.stderr.trim()) {
                    outputChannel.appendLine(result.stderr.trim());
                }
            }
        );
    } catch (error) {
        if (runtime.isCancelled(error)) {
            outputChannel.appendLine('Pandoc installation cancelled.');
            void vscode.window.showInformationMessage('Pandoc installation cancelled.');
            return;
        }

        outputChannel.appendLine(`Pandoc installation failed: ${getErrorMessage(error)}`);
        await showManualPandocInstallHelp(
            outputChannel,
            'Pandoc could not be installed automatically. Open the installation guide or check the output panel for details.'
        );
        return;
    }

    const installed = await runtime.resolvePandoc(settings.pandocPath);
    if (installed) {
        outputChannel.appendLine(`OK Pandoc: ${installed.command}`);
        outputChannel.appendLine(`   ${installed.versionLine}`);
        void vscode.window.showInformationMessage(`Pandoc installed: ${installed.versionLine}`);
        return;
    }

    // The package manager finished, but the binary is not visible yet — a
    // fresh PATH needs a reload on some systems.
    void vscode.window.showInformationMessage(
        'Pandoc installation finished, but Pandoc was not detected yet. Reload the window or run "Check Export Environment".'
    );
}

async function showManualPandocInstallHelp(outputChannel: vscode.OutputChannel, message?: string): Promise<void> {
    const installHelp = getPandocInstallHelp();
    outputChannel.appendLine(installHelp);

    const openGuideLabel = 'Open Install Guide';
    const choice = await vscode.window.showWarningMessage(
        message ?? `Pandoc could not be installed automatically. ${installHelp}`,
        openGuideLabel
    );
    if (choice === openGuideLabel) {
        await vscode.env.openExternal(vscode.Uri.parse(PANDOC_INSTALL_GUIDE_URL));
    }
}

/**
 * Install the Mermaid CLI (`mmdc`) globally with npm.
 *
 * The CLI is optional: when it stays missing, the `auto` renderer keeps using
 * the Mermaid Ink API fallback. Installing is still useful for local,
 * privacy-preserving rendering.
 */
export async function installMermaidCli(
    outputChannel: vscode.OutputChannel,
    runtime: InstallCommandRuntime = defaultInstallRuntime
): Promise<void> {
    if (!requireTrustedWorkspace()) {
        return;
    }

    const scopeUri = vscode.Uri.file(vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? process.cwd());
    const settings = readSettings(scopeUri);

    const existing = await runtime.resolveMermaidCli(settings.mermaidCliPath, scopeUri.fsPath);
    if (existing) {
        void vscode.window.showInformationMessage(`Mermaid CLI is already installed: ${existing.versionLine}`);
        return;
    }

    const installer = getMermaidCliInstaller(runtime.platform);
    const npm = await runtime.resolveExecutable(installer.commandCandidates, ['--version']);
    if (!npm) {
        outputChannel.appendLine('MISSING npm');
        await showManualMermaidCliInstallHelp(
            outputChannel,
            `Mermaid CLI needs Node.js and npm. Install Node.js from ${NODE_DOWNLOAD_URL} and then run "${MERMAID_CLI_INSTALL_COMMAND}".`,
            'Open Node.js Download',
            NODE_DOWNLOAD_URL
        );
        return;
    }

    outputChannel.appendLine(`Installing Mermaid CLI with npm: ${installer.displayCommand}`);
    try {
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: 'Installing Mermaid CLI',
                cancellable: true
            },
            async (progress, token) => {
                progress.report({ message: installer.displayCommand });
                const result = await runtime.runCommand(npm.command, installer.args, {
                    shell: npm.useShell,
                    token
                });
                if (result.stdout.trim()) {
                    outputChannel.appendLine(result.stdout.trim());
                }
                if (result.stderr.trim()) {
                    outputChannel.appendLine(result.stderr.trim());
                }
            }
        );
    } catch (error) {
        if (runtime.isCancelled(error)) {
            outputChannel.appendLine('Mermaid CLI installation cancelled.');
            void vscode.window.showInformationMessage('Mermaid CLI installation cancelled.');
            return;
        }

        outputChannel.appendLine(`Mermaid CLI installation failed: ${getErrorMessage(error)}`);
        await showManualMermaidCliInstallHelp(
            outputChannel,
            `Mermaid CLI could not be installed automatically. Run "${MERMAID_CLI_INSTALL_COMMAND}" manually or check the output panel for details.`
        );
        return;
    }

    const installed = await runtime.resolveMermaidCli(settings.mermaidCliPath, scopeUri.fsPath);
    if (installed) {
        outputChannel.appendLine(`OK Mermaid CLI: ${installed.command}`);
        outputChannel.appendLine(`   ${installed.versionLine}`);
        void vscode.window.showInformationMessage(`Mermaid CLI installed: ${installed.versionLine}`);
        return;
    }

    void vscode.window.showInformationMessage(
        'Mermaid CLI installation finished, but mmdc was not detected yet. Reload the window, install Node.js if npm is missing, or set mdocxConverter.mermaidCliPath.'
    );
}

async function showManualMermaidCliInstallHelp(
    outputChannel: vscode.OutputChannel,
    message: string,
    actionLabel = 'Open Mermaid CLI Docs',
    actionUrl = MERMAID_CLI_DOCS_URL
): Promise<void> {
    outputChannel.appendLine(`   ${MERMAID_CLI_INSTALL_COMMAND}`);
    const choice = await vscode.window.showWarningMessage(message, actionLabel);
    if (choice === actionLabel) {
        await vscode.env.openExternal(vscode.Uri.parse(actionUrl));
    }
}

function getPandocInstallHelp(): string {
    if (process.platform === 'win32') {
        return 'Install with "winget install --id JohnMacFarlane.Pandoc" or set mdocxConverter.pandocPath.';
    }

    if (process.platform === 'darwin') {
        return 'Install with "brew install pandoc" or set mdocxConverter.pandocPath.';
    }

    return 'Install from https://pandoc.org/installing.html or set mdocxConverter.pandocPath.';
}

async function resolvePandoc(
    configuredPath: string,
    token?: CancellationToken
): Promise<ResolvedExecutable | undefined> {
    const pandoc = await resolveExecutable(getPandocCandidates(configuredPath), ['--version'], token);
    return pandoc;
}

async function resolveMermaidCli(
    configuredPath: string,
    markdownPath: string,
    token?: CancellationToken
): Promise<ResolvedExecutable | undefined> {
    const mermaid = await resolveExecutable(
        getMermaidCandidates(configuredPath, markdownPath),
        ['--version'],
        token
    );
    return mermaid;
}

function getPandocCandidates(configuredPath: string): string[] {
    const candidates = [
        configuredPath,
        'pandoc'
    ];

    if (process.platform === 'win32') {
        const localAppData = process.env.LOCALAPPDATA;
        const programFiles = process.env.ProgramFiles;
        const programFilesX86 = process.env['ProgramFiles(x86)'];

        candidates.push(
            localAppData ? path.join(localAppData, 'Pandoc', 'pandoc.exe') : '',
            localAppData ? path.join(localAppData, 'Microsoft', 'WinGet', 'Links', 'pandoc.exe') : '',
            ...findWingetPandocCandidates(localAppData),
            programFiles ? path.join(programFiles, 'Pandoc', 'pandoc.exe') : '',
            programFilesX86 ? path.join(programFilesX86, 'Pandoc', 'pandoc.exe') : ''
        );
    } else if (process.platform === 'darwin') {
        // The Extension Host often has a narrower PATH than a login shell, so
        // the Homebrew and MacPorts prefixes are probed explicitly.
        candidates.push(
            '/opt/homebrew/bin/pandoc',
            '/usr/local/bin/pandoc',
            '/opt/local/bin/pandoc'
        );
    } else {
        candidates.push(
            '/usr/bin/pandoc',
            '/usr/local/bin/pandoc',
            '/snap/bin/pandoc',
            '/home/linuxbrew/.linuxbrew/bin/pandoc'
        );
    }

    return uniqueNonEmpty(candidates);
}

function findWingetPandocCandidates(localAppData: string | undefined): string[] {
    if (!localAppData) {
        return [];
    }

    const packagesDir = path.join(localAppData, 'Microsoft', 'WinGet', 'Packages');
    try {
        return fs.readdirSync(packagesDir, { withFileTypes: true })
            .filter((entry) => entry.isDirectory() && entry.name.startsWith('JohnMacFarlane.Pandoc_'))
            .flatMap((entry) => findFilesNamed(path.join(packagesDir, entry.name), 'pandoc.exe'));
    } catch {
        return [];
    }
}

function findFilesNamed(searchRoot: string, fileName: string): string[] {
    const found: string[] = [];
    const stack = [searchRoot];

    while (stack.length > 0) {
        const current = stack.pop();
        if (!current) {
            continue;
        }

        let entries: fs.Dirent[];
        try {
            entries = fs.readdirSync(current, { withFileTypes: true });
        } catch {
            continue;
        }

        for (const entry of entries) {
            const fullPath = path.join(current, entry.name);
            if (entry.isDirectory()) {
                stack.push(fullPath);
            } else if (entry.isFile() && entry.name.toLowerCase() === fileName.toLowerCase()) {
                found.push(fullPath);
            }
        }
    }

    return found;
}

function getMermaidCandidates(configuredPath: string, markdownPath: string): string[] {
    const workspaceFolder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(markdownPath))?.uri.fsPath;
    const commandName = process.platform === 'win32' ? 'mmdc.cmd' : 'mmdc';
    const candidates = [
        configuredPath,
        workspaceFolder ? path.join(workspaceFolder, 'node_modules', '.bin', commandName) : '',
        'mmdc',
        commandName
    ];

    if (process.platform === 'win32') {
        const appData = process.env.APPDATA;
        candidates.push(appData ? path.join(appData, 'npm', 'mmdc.cmd') : '');
    } else {
        candidates.push(
            '/usr/local/bin/mmdc',
            '/opt/homebrew/bin/mmdc',
            path.join(os.homedir(), '.npm-global', 'bin', 'mmdc')
        );
    }

    return uniqueNonEmpty(candidates);
}

function uniqueNonEmpty(candidates: string[]): string[] {
    return [...new Set(candidates.map((candidate) => candidate.trim()).filter(Boolean))];
}

export async function resolveExecutable(
    candidates: string[],
    versionArgs: string[],
    token?: CancellationToken
): Promise<ResolvedExecutable | undefined> {
    const seen = new Set<string>();

    for (const candidate of candidates) {
        const normalized = candidate.trim();
        if (!normalized || seen.has(normalized)) {
            continue;
        }

        seen.add(normalized);

        try {
            throwIfCancellationRequested(token);
            const useShell = shouldRunThroughShell(normalized);
            const { stdout, stderr } = await execExecutable(normalized, versionArgs, {
                windowsHide: true,
                shell: useShell,
                timeoutMs: EXECUTABLE_PROBE_TIMEOUT_MS,
                token
            });

            const versionLine = [stdout, stderr]
                .join('\n')
                .split(/\r?\n/)
                .map((line) => line.trim())
                .find(Boolean) ?? 'version info unavailable';

            return {
                command: normalized,
                versionLine,
                useShell
            };
        } catch (error) {
            if (error instanceof ProcessCancelledError || token?.isCancellationRequested) {
                throw new ProcessCancelledError();
            }
            // Try the next candidate.
        }
    }

    return undefined;
}

async function runPandoc(options: {
    pandoc: ResolvedExecutable;
    sourceMarkdownPath: string;
    originalMarkdownPath: string;
    outputPath: string;
    referenceDocx?: string;
    settings: ExportSettings;
    documentTitle: string;
    tempDir?: string;
    outputChannel: vscode.OutputChannel;
    token?: CancellationToken;
}): Promise<void> {
    const { pandoc, sourceMarkdownPath, originalMarkdownPath, outputPath, referenceDocx, settings, documentTitle, tempDir, outputChannel } = options;
    const resourcePathSeparator = process.platform === 'win32' ? ';' : ':';
    const resourcePathEntries = [
        path.dirname(originalMarkdownPath),
        tempDir
    ].filter((entry): entry is string => Boolean(entry));

    const args = [
        sourceMarkdownPath,
        '--from',
        'gfm+raw_html',
        '--to',
        'docx',
        '--output',
        outputPath,
        '--resource-path',
        resourcePathEntries.join(resourcePathSeparator)
    ];

    if (referenceDocx) {
        args.push('--reference-doc', referenceDocx);
    }

    const styleMetadata = buildPandocMetadata(settings);
    // The title is metadata of its own: pandoc writes it into the DOCX core
    // properties, where the style overrides never reach.
    const metadata: Record<string, string> = {
        ...styleMetadata,
        title: documentTitle
    };

    for (const [key, value] of Object.entries(metadata)) {
        args.push('--metadata', `${key}=${value}`);
    }

    if (Object.keys(styleMetadata).length > 0) {
        outputChannel.appendLine(`Style profile: ${settings.styleProfile}`);
        outputChannel.appendLine(`Pandoc metadata overrides: ${Object.entries(styleMetadata).map(([key, value]) => `${key}=${value}`).join(', ')}`);
    }

    outputChannel.appendLine(`Running Pandoc with args: ${args.join(' ')}`);

    try {
        throwIfCancellationRequested(options.token);

        const result = await runExecutable(pandoc.command, args, {
            shell: pandoc.useShell,
            cwd: path.dirname(originalMarkdownPath),
            token: options.token
        });

        if (result.stdout.trim()) {
            outputChannel.appendLine(result.stdout.trim());
        }

        if (result.stderr.trim()) {
            outputChannel.appendLine(result.stderr.trim());
        }

    } catch (error) {
        if (error instanceof ProcessCancelledError) {
            throw new ExportCancelledError();
        }

        const message = getProcessErrorMessage(error);
        throw new UserFacingError(message);
    }
}

function buildPandocMetadata(settings: ExportSettings): Record<string, string> {
    return buildProfileMetadata({
        profile: settings.styleProfile,
        bodyFont: settings.bodyFont,
        bodySizePt: settings.bodySizePt,
        lineSpacing: settings.lineSpacing
    });
}

async function applyDocxStyleOverrides(
    outputPath: string,
    settings: ExportSettings,
    styleOverrides: DocxStyleOverride[]
): Promise<void> {
    const zip = new AdmZip(outputPath);
    // Some zip writers store the OPC part names with backslash separators,
    // so the lookup has to tolerate them — otherwise the overrides are
    // skipped in silence and the export keeps the template's formatting.
    const stylesEntry = findDocxPart(zip, 'word/styles.xml');
    if (stylesEntry) {
        let stylesXml = stylesEntry.getData().toString('utf8');
        for (const override of styleOverrides) {
            stylesXml = upsertStyleOverride(stylesXml, override);
        }
        // Repairing the order is not an override: it applies to every
        // profile, including the ones that write no overrides at all.
        stylesXml = normalizeDocxStyleOrder(stylesXml);
        // Pass the entry object, not its name: adm-zip looks a name up
        // literally and does nothing at all when it finds no match.
        zip.updateFile(stylesEntry, Buffer.from(stylesXml, 'utf8'));
    }

    if (hasMarginOverrides(settings)) {
        const documentEntry = findDocxPart(zip, 'word/document.xml');
        if (documentEntry) {
            const documentXml = updateDocumentMargins(documentEntry.getData().toString('utf8'), settings);
            zip.updateFile(documentEntry, Buffer.from(documentXml, 'utf8'));
        }
    }

    zip.writeZip(outputPath);
}

function resolveMarginMm(settings: ExportSettings) {
    return resolveMarginsMm(settings.styleProfile, {
        top: settings.marginTopMm,
        bottom: settings.marginBottomMm,
        left: settings.marginLeftMm,
        right: settings.marginRightMm
    });
}

function hasMarginOverrides(settings: ExportSettings): boolean {
    const margins = resolveMarginMm(settings);
    return Boolean(margins.top || margins.bottom || margins.left || margins.right);
}

function updateDocumentMargins(documentXml: string, settings: ExportSettings): string {
    const margins = resolveMarginMm(settings);
    return documentXml.replace(/<w:pgMar\b[^>]*\/>/g, (pgMarXml) => {
        const marginUpdates = [
            { attr: 'w:top', value: margins.top },
            { attr: 'w:bottom', value: margins.bottom },
            { attr: 'w:left', value: margins.left },
            { attr: 'w:right', value: margins.right }
        ];

        let updated = pgMarXml;
        for (const margin of marginUpdates) {
            if (margin.value) {
                updated = upsertXmlAttribute(updated, margin.attr, String(mmToTwips(margin.value)));
            }
        }

        return updated;
    });
}

function mmToTwips(value: number): number {
    return Math.round(value * 56.6929133858);
}

async function runExecutable(
    command: string,
    args: string[],
    options: {
        cwd?: string;
        shell?: boolean;
        token?: CancellationToken;
    }
): Promise<{ stdout: string; stderr: string; }> {
    return execExecutable(command, args, {
        cwd: options.cwd,
        shell: options.shell,
        windowsHide: true,
        maxBuffer: DEFAULT_MAX_BUFFER,
        token: options.token
    });
}

async function openExportedDocx(outputPath: string, outputChannel: vscode.OutputChannel): Promise<void> {
    if (process.platform === 'win32') {
        try {
            await revealInWindowsExplorer(outputPath);
            return;
        } catch (error) {
            outputChannel.appendLine(`Could not reveal DOCX in Explorer: ${getErrorMessage(error)}`);
        }
    }

    try {
        const opened = await vscode.env.openExternal(vscode.Uri.file(outputPath));
        if (opened) {
            return;
        }

        outputChannel.appendLine('VS Code reported that the DOCX file could not be opened externally.');
    } catch (error) {
        outputChannel.appendLine(`Could not open DOCX automatically: ${getErrorMessage(error)}`);
    }

    void vscode.window.showWarningMessage(`DOCX exported, but it could not be opened automatically: ${outputPath}`);
}

function revealInWindowsExplorer(outputPath: string): Promise<void> {
    return new Promise((resolve, reject) => {
        const child = spawn('explorer.exe', ['/select,', outputPath], {
            detached: true,
            stdio: 'ignore',
            windowsHide: true
        });

        child.once('error', reject);
        child.once('spawn', () => {
            child.unref();
            resolve();
        });
    });
}

function logMissingLocalImages(markdownPath: string, markdownText: string, outputChannel: vscode.OutputChannel): void {
    const imageRegex = /!\[[^\]]*]\(([^)]+)\)/g;
    const markdownDir = path.dirname(markdownPath);
    const missingImages = new Set<string>();

    for (const match of markdownText.matchAll(imageRegex)) {
        const rawTarget = match[1].trim().replace(/^<|>$/g, '');
        if (!rawTarget || /^(https?:|data:|file:)/i.test(rawTarget)) {
            continue;
        }

        const imagePath = path.resolve(markdownDir, rawTarget);
        if (!fs.existsSync(imagePath)) {
            missingImages.add(rawTarget);
        }
    }

    for (const missingImage of missingImages) {
        outputChannel.appendLine(`Warning: image not found relative to markdown file: ${missingImage}`);
    }
}

async function exists(targetPath: string): Promise<boolean> {
    try {
        await fsp.access(targetPath, fs.constants.F_OK);
        return true;
    } catch {
        return false;
    }
}

function getProcessErrorMessage(error: unknown): string {
    const defaultMessage = 'Pandoc export failed. Check the output panel for details.';
    if (!isExecFileError(error)) {
        return defaultMessage;
    }

    const details = [error.stdout, error.stderr, error.message]
        .filter((value): value is string => Boolean(value))
        .join('\n');

    if (/Permission denied|Access is denied|EPERM/i.test(details)) {
        return 'The DOCX file could not be written. Close the target DOCX in Word and try again.';
    }

    if (/Cannot decode image|image.*not found|could not fetch resource/i.test(details)) {
        return 'Pandoc could not resolve one or more images. Check the image paths in the Markdown file.';
    }

    if (/Unknown reader|Unknown extension|mermaid/i.test(details)) {
        return 'The Markdown content uses syntax that Pandoc or the Mermaid preprocessing step could not handle. Check the output panel for the exact block.';
    }

    return defaultMessage;
}

function getErrorMessage(error: unknown): string {
    if (error instanceof UserFacingError) {
        return error.message;
    }

    if (error instanceof Error) {
        return error.message;
    }

    return 'Export failed for an unknown reason.';
}

function isExecFileError(error: unknown): error is NodeJS.ErrnoException & { stdout?: string; stderr?: string; } {
    return typeof error === 'object' && error !== null;
}
