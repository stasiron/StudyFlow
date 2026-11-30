/*
 * Checklista do odhaczania. Kliknięcie w punkt go zaznacza; stan pamiętany w przeglądarce (jeśli się da).
 * Użycie:
 *   <ol class="checklist" data-id="unikalna-nazwa">
 *     <li>Krok…</li>
 *   </ol>
 * Pod listą pojawia się licznik i przycisk „Wyczyść”. Na wydruku: puste kwadraciki.
 */
(function () {
  function load(k) { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { return []; } }
  function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function init() {
    document.querySelectorAll('.checklist').forEach(function (list) {
      var key = 'checklist:' + location.pathname + ':' + (list.dataset.id || '');
      var items = Array.prototype.slice.call(list.children);
      var state = load(key);
      var bar = document.createElement('div');
      bar.className = 'checklist-bar';
      var count = document.createElement('span');
      var reset = document.createElement('button');
      reset.type = 'button'; reset.textContent = 'Wyczyść';
      bar.append(count, reset);
      list.after(bar);
      function render() {
        var n = 0;
        items.forEach(function (li, i) { var on = !!state[i]; li.classList.toggle('done', on); li.setAttribute('aria-checked', on); if (on) n++; });
        count.textContent = 'Odhaczone: ' + n + '/' + items.length + (n === items.length ? ' ✓' : '');
      }
      items.forEach(function (li, i) {
        li.setAttribute('role', 'checkbox'); li.tabIndex = 0;
        function toggle(e) {
          if (e.target.closest('a, details, summary, button, input')) return;
          state[i] = !state[i]; save(key, state); render();
        }
        li.addEventListener('click', toggle);
        li.addEventListener('keydown', function (e) { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggle(e); } });
      });
      reset.addEventListener('click', function () { state = []; save(key, state); render(); });
      render();
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
