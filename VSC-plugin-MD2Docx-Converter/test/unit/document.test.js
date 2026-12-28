const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { collectMarkdownFiles, extractDocumentTitle, isSameDocumentPath, resolveDocumentTitle, sanitizeFileName } = require('../../out/document.js');

test('extractDocumentTitle returns the first ATX heading', () => {
    assert.equal(extractDocumentTitle('# 标题\n\n正文'), '标题');
    assert.equal(extractDocumentTitle('前言\n\n# 第二段里的 H1'), '第二段里的 H1');
});

test('extractDocumentTitle strips trailing hashes and whitespace', () => {
    assert.equal(extractDocumentTitle('##   Spaced Title   ##'), 'Spaced Title');
});

test('extractDocumentTitle keeps hash characters that belong to the title text', () => {
    assert.equal(extractDocumentTitle('# C#'), 'C#');
    assert.equal(extractDocumentTitle('# F# Guide'), 'F# Guide');
    assert.equal(extractDocumentTitle('# Title###'), 'Title###');
});

test('extractDocumentTitle ignores setext headings', () => {
    assert.equal(extractDocumentTitle('Setext\n======\n'), undefined);
});

test('extractDocumentTitle accepts any ATX heading level', () => {
    assert.equal(extractDocumentTitle('## 只有二级标题'), '只有二级标题');
    assert.equal(extractDocumentTitle('### 三级标题'), '三级标题');
});

test('extractDocumentTitle ignores seven or more hashes', () => {
    assert.equal(extractDocumentTitle('####### 不是标题'), undefined);
});

test('resolveDocumentTitle prefers the configured title', () => {
    assert.equal(resolveDocumentTitle('# From H1', 'Configured', '/tmp/a.md'), 'Configured');
});

test('resolveDocumentTitle falls back to the heading then the filename', () => {
    assert.equal(resolveDocumentTitle('# From H1', '', '/tmp/a.md'), 'From H1');
    assert.equal(resolveDocumentTitle('no heading', '', '/tmp/report.md'), 'report');
});

test('sanitizeFileName replaces illegal characters', () => {
    assert.equal(sanitizeFileName('a/b\\c:d*e?f"g<h>i|j'), 'a_b_c_d_e_f_g_h_i_j');
    assert.equal(sanitizeFileName('   '), 'document');
    assert.equal(sanitizeFileName('正常文件名'), '正常文件名');
});

test('extractDocumentTitle ignores headings inside fenced code blocks', () => {
    assert.equal(extractDocumentTitle('```bash\n# Install the thing\nnpm i\n```'), undefined);
    assert.equal(extractDocumentTitle('````bash\n# Install the thing\nnpm i\n````'), undefined);
    assert.equal(extractDocumentTitle('```bash\n# Install the thing\nnpm i\n````'), undefined);
    assert.equal(extractDocumentTitle(' ~~~bash\n# Install the thing\nnpm i\n ~~~'), undefined);
    assert.equal(extractDocumentTitle('```\n# not a title\n```\n\n# Real Title'), 'Real Title');
    assert.equal(extractDocumentTitle('```\n# not a title\n```\n\n~~~\n# also not a title\n~~~\n\n# Real Title'), 'Real Title');
});

test('resolveDocumentTitle handles Windows paths', () => {
    assert.equal(resolveDocumentTitle('no heading', '', 'C:\\dir\\report.md'), 'report');
    assert.equal(resolveDocumentTitle('no heading', '', 'C:/dir/report.md'), 'report');
});

test('collectMarkdownFiles walks nested folders and returns a sorted list', async (t) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mdocx-collect-'));
    t.after(() => fs.rmSync(root, { recursive: true, force: true }));

    fs.mkdirSync(path.join(root, 'sub', 'deep'), { recursive: true });
    fs.writeFileSync(path.join(root, 'b.md'), '# B\n');
    fs.writeFileSync(path.join(root, 'a.MD'), '# A\n');
    fs.writeFileSync(path.join(root, 'sub', 'c.md'), '# C\n');
    fs.writeFileSync(path.join(root, 'sub', 'deep', 'd.md'), '# D\n');
    fs.writeFileSync(path.join(root, 'notes.txt'), 'not markdown\n');
    fs.writeFileSync(path.join(root, 'sub', 'image.png'), 'not markdown\n');

    const files = await collectMarkdownFiles(root);
    const relative = files.map((file) => path.relative(root, file).replace(/\\/g, '/'));
    assert.deepEqual(relative, ['a.MD', 'b.md', 'sub/c.md', 'sub/deep/d.md']);
});

test('collectMarkdownFiles skips hidden folders and node_modules', async (t) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mdocx-collect-skip-'));
    t.after(() => fs.rmSync(root, { recursive: true, force: true }));

    for (const folder of ['.hidden', 'node_modules']) {
        fs.mkdirSync(path.join(root, folder), { recursive: true });
        fs.writeFileSync(path.join(root, folder, 'ignored.md'), '# Ignored\n');
    }
    fs.writeFileSync(path.join(root, 'kept.md'), '# Kept\n');

    const files = await collectMarkdownFiles(root);
    assert.deepEqual(files, [path.join(root, 'kept.md')]);
});

test('isSameDocumentPath compares Windows paths case-insensitively', () => {
    assert.equal(isSameDocumentPath('D:\\Docs\\report.md', 'd:\\docs\\REPORT.MD', 'win32'), true);
    assert.equal(isSameDocumentPath('D:\\Docs\\a.md', 'D:\\Docs\\b.md', 'win32'), false);
});

test('isSameDocumentPath keeps POSIX paths case-sensitive', () => {
    assert.equal(isSameDocumentPath('/home/user/Doc.md', '/home/user/doc.md', 'linux'), false);
    assert.equal(isSameDocumentPath('/home/user/./Doc.md', '/home/user/Doc.md', 'linux'), true);
});
