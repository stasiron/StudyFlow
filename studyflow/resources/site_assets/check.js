/*
 * Sprawdzarka wyniku liczbowego – wpisujesz liczbę i od razu wiesz, czy jest dobra.
 * Użycie:
 * <div class="check" data-answer="7.07" data-tol="0.02">
 *   <p class="check-prompt">Policz |a|</p>
 *   <div class="check-hint">Podpowiedź po 1. błędzie</div>          (opcjonalnie)
 *   <div class="check-solution">Pełne rozwiązanie po 2. błędzie</div> (opcjonalnie)
 * </div>
 * Akceptuje przecinek lub kropkę. Tolerancja bezwzględna (data-tol, domyślnie 0.01).
 */
(function () {
  function init() {
    document.querySelectorAll('.check').forEach(function (box) {
      var ans = parseFloat(box.dataset.answer);
      var tol = parseFloat(box.dataset.tol || '0.01');
      var hint = box.querySelector('.check-hint');
      var sol = box.querySelector('.check-solution');
      [hint, sol].forEach(function (el) { if (el) el.style.display = 'none'; });

      var row = document.createElement('div');
      row.className = 'check-row';
      var input = document.createElement('input');
      input.type = 'text'; input.inputMode = 'decimal'; input.placeholder = 'wynik…';
      var btn = document.createElement('button');
      btn.type = 'button'; btn.textContent = 'Sprawdź';
      var fb = document.createElement('span');
      fb.className = 'check-fb';
      row.append(input, btn, fb);
      var anchor = box.querySelector('.check-prompt');
      if (anchor) anchor.after(row); else box.prepend(row);

      var tries = 0, done = false;
      function show(el) {
        if (!el) return;
        el.style.display = 'block';
        if (window.renderMathInElement) window.renderMathInElement(el, window.MATH_OPTS);
      }
      function check() {
        if (done) return;
        var v = parseFloat(input.value.replace(',', '.').replace('−', '-'));
        if (isNaN(v)) { fb.textContent = 'Wpisz liczbę.'; fb.className = 'check-fb'; return; }
        tries++;
        if (Math.abs(v - ans) <= tol) {
          done = true;
          fb.textContent = '✓ Dobrze' + (tries > 1 ? ' (za ' + tries + '. razem)' : '!');
          fb.className = 'check-fb ok';
          box.classList.add('solved');
          input.disabled = true; btn.disabled = true;
          show(sol);
        } else {
          fb.textContent = '✗ Jeszcze nie.' + (tries === 1 && hint ? ' Zerknij na podpowiedź.' : tries >= 2 ? ' Zobacz rozwiązanie poniżej.' : '');
          fb.className = 'check-fb bad';
          if (tries === 1) show(hint);
          if (tries >= 2) show(sol);
        }
      }
      btn.addEventListener('click', check);
      input.addEventListener('keydown', function (e) { if (e.key === 'Enter') check(); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
