/*
 * StudyFlow — ile czasu spędzasz na stronie nauki (tylko w aplikacji StudyFlow na Twoim komputerze).
 * Liczy tylko aktywny czas: strona jest widoczna, okno ma fokus i w ostatnich minutach coś robiłeś
 * (mysz, klawiatura, przewijanie). Co 30 s wysyła sumę do StudyFlow (/api/study-time).
 * Na stronie opublikowanej w internecie albo w Tailnet nic nie robi (adres nie zaczyna się od /nauka/).
 * W ramce czytnika panelu też nie: tam czas liczy panel (ramka ma inny origin i nie widzi fokusu panelu).
 */
(function () {
  if (window.__sfTime || location.pathname.indexOf('/nauka/') !== 0 || window.parent !== window) return;
  window.__sfTime = true;
  var IDLE = 3 * 60 * 1000, TICK = 5000, FLUSH = 30000;
  var path = decodeURIComponent(location.pathname.slice('/nauka/'.length)) || 'index.html';
  var acc = 0, last = Date.now(), lastAct = Date.now(), lastFlush = Date.now();
  function focused() {
    try { if (window.parent !== window && window.parent.document.hasFocus()) return true; } catch (e) { /* inna domena */ }
    return document.hasFocus();
  }
  function active() { return document.visibilityState === 'visible' && focused() && Date.now() - lastAct < IDLE; }
  function act() { lastAct = Date.now(); }
  ['mousemove', 'mousedown', 'keydown', 'scroll', 'wheel', 'touchstart', 'focus'].forEach(function (e) {
    window.addEventListener(e, act, { passive: true, capture: true });
  });
  function flush() {
    var s = Math.round(acc / 1000);
    if (s < 1) return;
    acc = 0; lastFlush = Date.now();
    var body = JSON.stringify({ path: path, seconds: s });
    if (!(navigator.sendBeacon && navigator.sendBeacon('/api/study-time', new Blob([body], { type: 'application/json' })))) {
      try { fetch('/api/study-time', { method: 'POST', body: body, headers: { 'Content-Type': 'application/json' }, keepalive: true }); } catch (e) { /* bez znaczenia */ }
    }
  }
  setInterval(function () {
    var now = Date.now();
    if (active()) acc += Math.min(now - last, TICK * 2);
    last = now;
    if (now - lastFlush >= FLUSH) flush();
  }, TICK);
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') flush(); });
  window.addEventListener('pagehide', flush);
})();
