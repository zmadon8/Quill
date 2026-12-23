/* Toast messages: close button on each; every message auto-dismisses after
   ~5s (paused on hover/focus). Repeats of the same message are shown once.
   Without JS the messages simply stay visible. */
(function () {
  var DELAY = 5000;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function remove(li) {
    if (!li.parentNode) { return; }
    var done = function () { if (li.parentNode) { li.parentNode.removeChild(li); } };
    if (reduce) { done(); return; }
    li.classList.add("toast-out");
    setTimeout(done, 300);
  }

  // Adds the close button and the 5 second timer (paused on hover/focus) to one pop-up.
  function attach(li) {
    if (li.getAttribute("data-toast-ready")) { return; }
    li.setAttribute("data-toast-ready", "1");
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "toast-close";
    btn.setAttribute("aria-label", "Dismiss");
    btn.textContent = "\u00d7";
    btn.addEventListener("click", function () { remove(li); });
    li.appendChild(btn);

    var timer = null;
    function start() { clearTimeout(timer); timer = setTimeout(function () { remove(li); }, DELAY); }
    function stop() { clearTimeout(timer); }
    li.addEventListener("mouseenter", stop);
    li.addEventListener("mouseleave", start);
    li.addEventListener("focusin", stop);
    li.addEventListener("focusout", start);
    start();
  }

  // Django messages: drop repeats of the same message, then give each one an x and a timer.
  var list = document.querySelector("[data-toasts]");
  if (list) {
    var seen = {};
    Array.prototype.slice.call(list.querySelectorAll("li")).forEach(function (li) {
      var key = li.className + "|" + li.textContent;
      if (seen[key]) { li.parentNode.removeChild(li); return; }
      seen[key] = true;
      attach(li);
    });
  }

  // Other pop-up notices (for example "Your Word memo is downloading") opt in with data-dismissible.
  Array.prototype.forEach.call(document.querySelectorAll("[data-dismissible]"), function (n) {
    n.classList.add("dismissible");
    attach(n);
  });
})();
