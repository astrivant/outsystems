import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import katex from 'katex';
import { validateMath } from './math.mjs';
import { checkMarkdown } from './check-markdown.mjs';

for (const formula of [
  String.raw`\frac{1}{2}+\sqrt{x^2}`,
  String.raw`\begin{aligned}a&=b+c\\d&=e\end{aligned}`,
  String.raw`\mathbb{E}[X]=\sum_{j=1}^{n}p_jx_j`,
  String.raw`\newcommand{\localvalue}{x^2}\localvalue`,
  String.raw`\boldsymbol{\theta}_{t+1}=\theta_t-\eta\nabla L`,
]) {
  test(`both math engines accept ${formula}`, () => {
    assert.doesNotThrow(() => validateMath(formula, true));
    assert.doesNotThrow(() => validateMath(formula, false));
  });
}

for (const formula of [String.raw`\unknowncommand{x}`, String.raw`\frac{1}{`, String.raw`\left(x`, String.raw`x__i`]) {
  test(`MathJax rejects ${formula}`, () => {
    assert.throws(() => validateMath(formula, true), /MathJax:/u);
  });
}

test('commands rendered as disabled markup by KaTeX are not silently accepted', () => {
  const disabled = String.raw`\href{https://example.test}{x}`;
  assert.doesNotThrow(() => katex.renderToString(disabled, { throwOnError: true, strict: 'error', trust: false }));
  assert.throws(() => validateMath(disabled, false), /MathJax:/u);
});

test('input processors and global macros are isolated between formulas', () => {
  validateMath(String.raw`\gdef\privateformula{x}\privateformula`, false);
  assert.throws(() => validateMath(String.raw`\privateformula`, false), /MathJax:/u);
});

test('syntax checks preserve Markdown literals and hosted delimiters', async () => {
  const source = [
    '# Equation examples', '',
    'Inline $\\frac{1}{2}$ and $`\\sqrt{x^2}`$.', '',
    '$$', String.raw`\begin{aligned}a&=b\\c&=d\end{aligned}`, '$$', '',
    '```math', String.raw`\sum_{j=1}^n j`, '```', '',
    'Code: `$not math`; price: \\$5 and <span>$</span>10.', '',
    '```latex', String.raw`\badlatex{`, '```', '',
  ].join('\n');
  assert.deepEqual(await checkMarkdown(source, 'README.md'), []);
});

test('valid TeX cannot hide a broken Markdown table', async () => {
  const source = '| Measure | Value |\n| --- | --- |\n| Norm | $|x|$ |\n';
  const errors = await checkMarkdown(source, 'README.md');
  assert.ok(errors.some((error) => /README\.md:3:.*delimiter/u.test(error)), errors.join('\n'));
  const safe = source.replace('$|x|$', String.raw`$\lvert x\rvert$`);
  assert.deepEqual(await checkMarkdown(safe, 'README.md'), []);
});

test('MathJax failures retain nested Markdown source locations', async () => {
  const errors = await checkMarkdown('# Title\n\n> ```math\n> \\unknowncommand{x}\n> ```\n', 'nested.md');
  assert.match(errors[0], /^nested\.md:3:3: Math: MathJax:/u);
});


// Exercise the actual CLI, including its failure status and diagnostic sink.
test('CLI fails invalid README math and keeps audit logs on stderr', () => {
  const directory = mkdtempSync(path.join(tmpdir(), 'markdown-math-'));
  try {
    const filename = path.join(directory, 'README.md');
    const entry = fileURLToPath(new URL('./check-markdown.mjs', import.meta.url));
    writeFileSync(filename, '# Example\n\n$\\unknowncommand{x}$\n');
    const invalid = spawnSync(process.execPath, [entry, filename], { encoding: 'utf8' });
    assert.equal(invalid.status, 1, invalid.stderr);
    assert.equal(invalid.stdout, '');
    assert.match(invalid.stderr, /README\.md:3:1: Math: MathJax:/u);
    writeFileSync(filename, '# Example\n\n$x^2$\n');
    const valid = spawnSync(process.execPath, [entry, '--debug', filename], { encoding: 'utf8' });
    assert.equal(valid.status, 0, valid.stderr);
    assert.equal(valid.stdout, '');
    assert.match(valid.stderr, /INFO Documentation syntax check completed/u);
    assert.match(valid.stderr, /DEBUG Checking documentation/u);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});


test('KaTeX output-only strictness warnings cannot silently drop display line breaks', () => {
  const formula = String.raw`a\\b`;
  assert.doesNotThrow(() => katex.renderToString(formula, { displayMode: true, strict: 'error' }));
  assert.throws(() => validateMath(formula, true), /KaTeX: newLineInDisplayMode/u);
});
