/*
 * StudyFlow — nawigacja kursu w lekcji: ← poprzednia · Spis lekcji · następna →.
 * Plan kursu bierze z ../kurs.js (StudyFlow zapisuje go z kurs.json przy każdej zmianie).
 * W lekcji:  <nav class="lesson-nav" data-current="0001-nazwa.html"></nav>
 * W ściądze: <nav class="lesson-nav" data-ref="1"></nav>
 * Na końcu <body>: <script src="../kurs.js"></script><script src="../../../../_assets/nav.js"></script>
 * Lekcja jeszcze niewygenerowana jest pokazana jako „(wkrótce)”, bez linku.
 */
(function () {
  // pomiar czasu nauki (czas.js leży obok nav.js) — każda lekcja ładuje nav.js, więc nie trzeba zmieniać lekcji
  try {
    var me = document.currentScript && document.currentScript.src;
    if (me && !window.__sfTime) { var t = document.createElement('script'); t.src = me.replace(/nav\.js(\?.*)?$/, 'czas.js'); t.defer = true; document.head.appendChild(t); }
  } catch (e) { /* bez pomiaru */ }
})();
(function () {
  var K = window.KURS || { lessons: [] };
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
  function label(l) { return 'Lekcja ' + esc(l.n) + ': ' + esc(l.title); }
  function init() {
    document.querySelectorAll('nav.lesson-nav').forEach(function (nav) {
      var toc = '<a href="../index.html">Spis lekcji</a>';
      if (nav.dataset.ref) { nav.innerHTML = '<span>' + toc + '</span><span></span>'; return; }
      var list = K.lessons || [], i = -1;
      list.forEach(function (l, k) { if (l.file === nav.dataset.current) i = k; });
      var prev = i > 0 ? list[i - 1] : null, next = i >= 0 && i < list.length - 1 ? list[i + 1] : null;
      function link(l, dir) {
        if (!l) return '<span></span>';
        var a = dir === 'prev' ? '← ' : '', b = dir === 'next' ? ' →' : '';
        if (!l.file) return '<span class="nav-soon">' + a + label(l) + ' (wkrótce)' + b + '</span>';
        return '<a href="' + encodeURI(l.file) + '">' + a + label(l) + b + '</a>';
      }
      nav.innerHTML = link(prev, 'prev') + '<span>' + toc + '</span>' + link(next, 'next');
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
