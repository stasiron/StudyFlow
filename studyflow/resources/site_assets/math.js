/*
 * Renderowanie wzorów (KaTeX). W <head> lekcji dodaj:
 * <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
 * <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
 * <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
 * <script defer src="../../../../_assets/math.js"></script>
 * Składnia: $...$ w linii, $$...$$ jako blok.
 */
window.MATH_OPTS = {
  delimiters: [
    { left: '$$', right: '$$', display: true },
    { left: '$', right: '$', display: false }
  ],
  throwOnError: false
};
window.addEventListener('DOMContentLoaded', function () {
  if (window.renderMathInElement) window.renderMathInElement(document.body, window.MATH_OPTS);
});
