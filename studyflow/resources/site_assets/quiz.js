/*
 * StudyFlow — quiz z natychmiastową informacją zwrotną. Pierwsza odpowiedź się liczy.
 * Użycie w lekcji:
 * <div class="quiz">
 *   <div class="q" data-answer="2">            <!-- indeks poprawnej odpowiedzi, od 0 -->
 *     <p class="q-prompt">Treść pytania</p>
 *     <div class="q-options"><button>A</button><button>B</button><button>C</button><button>D</button></div>
 *     <div class="q-explain">Wyjaśnienie (pokazywane po odpowiedzi)</div>
 *   </div>
 * </div>
 * <script src="../../../../_assets/quiz.js"></script>
 * Starszy format (<div class="quiz" data-answer="2">, numer od 1, przyciski bezpośrednio w .quiz) też działa.
 */
(function () {
  function legacy(q) {
    var buttons = q.querySelectorAll(':scope > button');
    var answer = parseInt(q.getAttribute('data-answer'), 10) - 1;
    var fb = q.querySelector('.feedback');
    buttons.forEach(function (b, i) {
      b.type = 'button';
      b.addEventListener('click', function () {
        buttons.forEach(function (x) { x.classList.remove('correct', 'wrong'); });
        if (i === answer) {
          b.classList.add('correct');
          if (fb) fb.textContent = '✓ Dobrze. ' + (q.getAttribute('data-explain') || '');
        } else {
          b.classList.add('wrong');
          if (fb) fb.textContent = '✗ Jeszcze raz — spróbuj przypomnieć sobie, zanim klikniesz.';
        }
      });
    });
  }

  function quiz(box) {
    var qs = box.querySelectorAll('.q[data-answer]');
    if (!qs.length) return;
    var answered = 0, correct = 0;
    var score = document.createElement('div');
    score.className = 'quiz-score';
    box.appendChild(score);
    function updateScore() {
      score.textContent = answered === qs.length
        ? 'Wynik: ' + correct + ' / ' + qs.length + (correct === qs.length ? ' – komplet!' : ' – wróć do pytań na czerwono.')
        : 'Odpowiedziano: ' + answered + ' / ' + qs.length;
    }
    qs.forEach(function (q, qi) {
      var ans = parseInt(q.dataset.answer, 10);
      var buttons = q.querySelectorAll('.q-options button');
      var explain = q.querySelector('.q-explain');
      var fb = document.createElement('div');
      fb.className = 'q-feedback';
      if (explain) explain.remove();
      var num = document.createElement('div');
      num.className = 'q-num';
      num.textContent = 'PYTANIE ' + (qi + 1);
      q.insertBefore(num, q.firstChild);
      q.appendChild(fb);
      buttons.forEach(function (b, i) {
        b.type = 'button';
        b.addEventListener('click', function () {
          buttons.forEach(function (x) { x.disabled = true; });
          if (buttons[ans]) buttons[ans].classList.add('correct');
          var ok = i === ans;
          if (!ok) b.classList.add('wrong');
          answered++; if (ok) correct++;
          fb.innerHTML = '<span class="verdict ' + (ok ? 'ok">Dobrze.' : 'bad">Nie tym razem.') + '</span> ' + (explain ? explain.innerHTML : '');
          fb.classList.add('show');
          if (window.renderMathInElement) window.renderMathInElement(fb, window.MATH_OPTS);
          updateScore();
        });
      });
    });
    updateScore();
  }

  function init() {
    document.querySelectorAll('.quiz').forEach(function (box) {
      if (box.hasAttribute('data-answer')) legacy(box); else quiz(box);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
