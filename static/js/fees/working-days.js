(function () {
  "use strict";
  // Working Days (D262): each month shows only its Number box or its Calendar, as its Number / Calendar choice says. The quick buttons
  // tick Monday to Friday, Monday to Saturday, or nothing. Without JavaScript both parts show and the choice decides what is saved.
  Array.prototype.forEach.call(document.querySelectorAll("[data-wd-month]"), function (box) {
    var numberPart = box.querySelector("[data-wd-number]");
    var calendarPart = box.querySelector("[data-wd-calendar]");
    var count = box.querySelector("[data-wd-count]");
    var radios = box.querySelectorAll("[data-wd-mode]");
    function days() { return box.querySelectorAll("input[type=checkbox][data-weekday]"); }
    function show() {
      var mode = "number";
      Array.prototype.forEach.call(radios, function (r) { if (r.checked) { mode = r.value; } });
      if (numberPart) { numberPart.hidden = mode !== "number"; }
      if (calendarPart) { calendarPart.hidden = mode !== "calendar"; }
    }
    function recount() {
      var n = 0;
      Array.prototype.forEach.call(days(), function (d) { if (d.checked) { n += 1; } });
      if (count) { count.textContent = n + " working day" + (n === 1 ? "" : "s") + " ticked"; }
    }
    Array.prototype.forEach.call(radios, function (r) { r.addEventListener("change", show); });
    Array.prototype.forEach.call(box.querySelectorAll("[data-wd-pick]"), function (btn) {
      btn.hidden = false;
      btn.addEventListener("click", function () {
        var upTo = parseInt(btn.getAttribute("data-wd-pick"), 10);   // weekday 0 is Monday
        Array.prototype.forEach.call(days(), function (d) { d.checked = parseInt(d.getAttribute("data-weekday"), 10) < upTo; });
        recount();
      });
    });
    box.addEventListener("change", function (e) { if (e.target && e.target.type === "checkbox") { recount(); } });
    show();
  });
})();
