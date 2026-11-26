/* StudyFlow — prosty quiz wielokrotnego wyboru.
   Użycie w lekcji:
   <div class="quiz" data-answer="2" data-explain="Dlaczego…">
     <div class="q">Pytanie?</div>
     <button>Odpowiedź A</button><button>Odpowiedź B</button><button>Odpowiedź C</button>
     <div class="feedback"></div>
   </div>
   <script src="../../../../_assets/quiz.js"></script>
   data-answer to numer poprawnej odpowiedzi liczony od 1. */
(function () {
  function init(q) {
    var buttons = q.querySelectorAll("button");
    var answer = parseInt(q.getAttribute("data-answer"), 10) - 1;
    var fb = q.querySelector(".feedback");
    buttons.forEach(function (b, i) {
      b.addEventListener("click", function () {
        buttons.forEach(function (x) { x.classList.remove("correct", "wrong"); });
        if (i === answer) {
          b.classList.add("correct");
          if (fb) fb.textContent = "✓ Dobrze. " + (q.getAttribute("data-explain") || "");
        } else {
          b.classList.add("wrong");
          if (fb) fb.textContent = "✗ Jeszcze raz — spróbuj przypomnieć sobie, zanim klikniesz.";
        }
      });
    });
  }
  document.querySelectorAll(".quiz[data-answer]").forEach(init);
})();
