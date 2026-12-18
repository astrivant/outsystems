import { mathjax } from '@mathjax/src/js/mathjax.js';
import { TeX } from '@mathjax/src/js/input/tex.js';
import { liteAdaptor } from '@mathjax/src/js/adaptors/liteAdaptor.js';
import { RegisterHTMLHandler } from '@mathjax/src/js/handlers/html.js';
import { STATE } from '@mathjax/src/js/core/MathItem.js';
import '@mathjax/src/js/input/tex/base/BaseConfiguration.js';
import '@mathjax/src/js/input/tex/ams/AmsConfiguration.js';
import '@mathjax/src/js/input/tex/newcommand/NewcommandConfiguration.js';
import '@mathjax/src/js/input/tex/begingroup/BegingroupConfiguration.js';
import '@mathjax/src/js/input/tex/boldsymbol/BoldsymbolConfiguration.js';
import '@mathjax/src/js/input/tex/color/ColorConfiguration.js';
import '@mathjax/src/js/input/tex/mathtools/MathtoolsConfiguration.js';
import '@mathjax/src/js/input/tex/textmacros/TextMacrosConfiguration.js';
import katex from 'katex';

RegisterHTMLHandler(liteAdaptor());

/**
 * Compile one formula through MathJax, then check the existing KaTeX portable subset.
 * A fresh input processor prevents definitions and counters leaking between expressions.
 * Only explicitly loaded packages run; no autoload, require, fonts or browser are used.
 * @param {string} formula TeX extracted from Markdown, without its delimiters.
 * @param {boolean} display Whether the source uses display rather than inline math.
 * @returns {void} Validation has no output or effects on caller-owned data.
 * @throws {Error} Either engine rejects the formula.
 */
export function validateMath(formula, display) {
  if (!formula.trim()) throw new Error('Empty math expression');
  try {
    const tex = new TeX({
      packages: ['base', 'ams', 'newcommand', 'begingroup', 'boldsymbol', 'color', 'mathtools', 'textmacros'],
      formatError(_jax, error) { throw error; },
    });
    const document = mathjax.document('', {
      InputJax: tex,
      compileError(_document, _math, error) { throw error; },
    });
    const tree = document.convert(formula, { display, end: STATE.CONVERT });
    tree.walkTree((node) => {
      if (node.isKind('merror')) throw new Error('MathJax produced an error node');
    });
  } catch (error) {
    throw new Error(`MathJax: ${error.message}`, { cause: error });
  }

  // Keep the existing GitLab/portable-math contract after GitHub-engine validation.
  // Per-expression macros also prevent KaTeX global definitions escaping this call.
  try {
    let warning;
    katex.renderToString(formula, {
      displayMode: display, throwOnError: true, trust: false, macros: {},
      // Some KaTeX strictness categories only change output, even in error mode.
      // Surface those as failures rather than silently removing a line break.
      strict(code, message) { warning ??= `${code}: ${message}`; return 'error'; },
    });
    if (warning) throw new Error(warning);
  } catch (error) {
    throw new Error(`KaTeX: ${error.message}`, { cause: error });
  }
}
