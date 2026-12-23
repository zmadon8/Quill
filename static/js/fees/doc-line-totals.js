// Live line totals on the memo form's document layout (moved out of memo_form.html for the Content-Security-Policy).
(function () {
  /* Live line-total calculator for the document form layout.
     For each fee line (appearances, conferences) multiplies count × rate and
     writes the formatted result into the [data-doc-line-total] span. */
  function stripCommas(s) { return (s || '').replace(/,/g, ''); }
  function fmt(n) {
    if (!isFinite(n) || n <= 0) return '–';
    // Indian grouping: last 3 digits, then groups of 2
    var s = Math.round(n).toString();
    if (s.length <= 3) return s;
    var last3 = s.slice(-3);
    var rest = s.slice(0, s.length - 3);
    return rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + last3;
  }
  function recalc(line) {
    var countEl = document.querySelector('[data-doc-count="' + line + '"]');
    var rateEl  = document.querySelector('[data-doc-rate="'  + line + '"]');
    var totalEl = document.querySelector('[data-doc-line-total="' + line + '"]');
    if (!countEl || !rateEl || !totalEl) return;
    var count = parseFloat(stripCommas(countEl.value)) || 0;
    var rate  = parseFloat(stripCommas(rateEl.value))  || 0;
    totalEl.textContent = fmt(count * rate);
  }
  ['appearances', 'conferences'].forEach(function (line) {
    ['[data-doc-count="' + line + '"]', '[data-doc-rate="' + line + '"]'].forEach(function (sel) {
      var el = document.querySelector(sel);
      if (el) el.addEventListener('input', function () { recalc(line); });
    });
    recalc(line);
  });
}());
