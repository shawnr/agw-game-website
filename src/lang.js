/* AG&W site languages.
 * - window.agwT(key, vars): text for scripts, read from the page's
 *   <template id="l10n-js"> (<p data-k="key">Text with {var}</p>), so the
 *   translated pages carry their own strings. See tools/l10n_site.py.
 * - window.agwT.plural(base, n, vars): picks base.one / .few / .many /
 *   .other by the page language's plural rules; {n} is the number.
 * - On English pages, a one-line notice offers the Ukrainian page to
 *   visitors whose browser asks for Ukrainian. Closing it is remembered.
 * Load this before the other scripts. */
(function () {
  var lang = document.documentElement.lang || 'en';
  var strings = {};
  var tpl = document.getElementById('l10n-js');
  if (tpl && tpl.content) {
    Array.prototype.forEach.call(tpl.content.querySelectorAll('[data-k]'), function (el) {
      strings[el.getAttribute('data-k')] = el.textContent.replace(/\s+/g, ' ').trim();
    });
  }

  function fill(text, vars) {
    return text.replace(/\{(\w+)\}/g, function (m, name) {
      return vars && vars[name] !== undefined ? String(vars[name]) : m;
    });
  }

  function agwT(key, vars) {
    return fill(strings[key] !== undefined ? strings[key] : key, vars);
  }

  var rules = null;
  try { rules = new Intl.PluralRules(lang); } catch (e) { /* old browser */ }

  agwT.plural = function (base, n, vars) {
    var form = rules ? rules.select(n) : (n === 1 ? 'one' : 'other');
    var key = strings[base + '.' + form] !== undefined ? base + '.' + form : base + '.other';
    var v = { n: n };
    for (var k in vars) v[k] = vars[k];
    return agwT(key, v);
  };

  window.agwT = agwT;

  /* --- "This page is also in Ukrainian" notice (English pages only) --- */
  var NOTICE = {
    uk: { text: 'Ця сторінка є й українською', close: 'Закрити' }
  };
  if (lang !== 'en') return;
  var wants = (navigator.languages || [navigator.language || '']).map(function (l) {
    return String(l).toLowerCase().split('-')[0];
  });
  var code = null;
  for (var i = 0; i < wants.length; i++) {
    if (wants[i] === 'en') return;          // English is asked for first: no notice
    if (NOTICE[wants[i]]) { code = wants[i]; break; }
  }
  if (!code) return;
  var alt = document.querySelector('link[rel="alternate"][hreflang="' + code + '"]');
  if (!alt) return;
  var storeKey = 'agw-lang-notice-' + code;
  try { if (localStorage.getItem(storeKey) === 'closed') return; } catch (e) { /* storage blocked */ }

  function show() {
    var bar = document.createElement('div');
    bar.className = 'lang-notice';
    bar.setAttribute('lang', code);
    var link = document.createElement('a');
    link.href = new URL(alt.getAttribute('href')).pathname;
    link.hreflang = code;
    link.textContent = NOTICE[code].text + ' ›';
    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'lang-notice-close';
    close.setAttribute('aria-label', NOTICE[code].close);
    close.textContent = '✕';
    close.addEventListener('click', function () {
      try { localStorage.setItem(storeKey, 'closed'); } catch (e) { /* storage blocked */ }
      bar.remove();
    });
    bar.appendChild(link);
    bar.appendChild(close);
    document.body.insertBefore(bar, document.body.firstChild);
  }
  if (document.body) show(); else document.addEventListener('DOMContentLoaded', show);
})();
