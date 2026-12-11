(function () {
  "use strict";
  // New Memo: one picker, Firm then Matter (active firms and matters only). Progressive enhancement over a plain GET form
  // (#memo-picker), which still works without JavaScript: its button reloads the page with ?firm=&matter= and the server fills the
  // defaults. With JavaScript there is no button: choosing a firm lists that firm's matters (grouped by Group), choosing a matter loads its
  // defaults at once (data-defaults-url). The memo form stays hidden until a firm and a matter are picked (New Firm / New Matter count).
  // "New Firm" and "New Matter" (value "new") are the first choices of the two lists: they show the boxes of the new firm / matter (they belong to
  // the memo form and are created with the memo, in one transaction on the server). A new firm always means a new matter.
  // Defaults never overwrite what you typed: a box is filled only when it is empty, or still holds what the last matter's defaults put there
  // (so switching matter replaces the old defaults, but a line you edited by hand is kept and the status line says how many were kept).
  var picker = document.querySelector("[data-memo-picker]");
  var form = document.querySelector("[data-memo-form]");
  if (!picker || !form || !window.fetch) { return; }
  var firmSel = picker.querySelector("[data-picker-firm]");
  var matterSel = picker.querySelector("[data-picker-matter]");
  var status = picker.querySelector("[data-picker-status]");
  var matterId = form.querySelector("[data-matter-id]");
  var firmId = form.querySelector("[data-firm-id]");
  var pickFirst = document.querySelector("[data-pick-first]");
  var pickerUrl = picker.getAttribute("data-picker-url");
  var defaultsUrl = picker.getAttribute("data-defaults-url");
  if (!firmSel || !matterSel || !matterId || !firmId || !pickerUrl || !defaultsUrl) { return; }
  var newFirmBox = document.querySelector("[data-new-firm]");
  var newMatterBox = document.querySelector("[data-new-matter]");
  var partnerSel = document.querySelector("[data-new-partner]");
  var clientSel = document.querySelector("[data-new-client]");
  var reloadSeq = 0, defaultsSeq = 0;   // separate counters: a list reload must not drop a defaults response, or the reverse
  var haveFallback = false;             // true once a matter was loaded, so the Settings defaults are known for a switch to New Matter
  var settingsFallback = {};            // Settings defaults sent with the last defaults response, used when a matter has no value

  function say(text) { if (status) { status.textContent = text || ""; } }
  function opt(value, text, selected) {
    var o = document.createElement("option");
    o.value = value; o.textContent = text; if (selected) { o.selected = true; }
    return o;
  }
  function getJSON(url) {
    return fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); });
  }
  function fillFirms(list, keep) {
    firmSel.textContent = "";
    firmSel.appendChild(opt("", "Choose a firm"));
    firmSel.appendChild(opt("new", "New Firm", keep === "new"));
    var found = false;
    list.forEach(function (f) {
      var on = String(f.id) === String(keep);
      found = found || on;
      firmSel.appendChild(opt(f.id, f.name, on));
    });
    if (!found && keep !== "new") { firmSel.value = ""; }
  }
  function fillMatters(groups, hasFirm) {
    matterSel.textContent = "";
    matterSel.appendChild(opt("", hasFirm ? "Choose a matter" : "Choose a firm first"));
    matterSel.disabled = !hasFirm;
    if (hasFirm) { matterSel.appendChild(opt("new", "New Matter")); }
    groups.forEach(function (g) {
      var parent = matterSel;
      if (groups.length > 1) {
        parent = document.createElement("optgroup"); parent.label = g.name; matterSel.appendChild(parent);
      }
      g.matters.forEach(function (m) { parent.appendChild(opt(m.id, m.name)); });
    });
  }
  function fillChoices(sel, list, blank) {
    if (!sel) { return; }
    var keep = sel.value;
    sel.textContent = "";
    sel.appendChild(opt("", blank));
    list.forEach(function (x) { sel.appendChild(opt(x.id, x.name)); });
    sel.value = keep;
    if (sel.value !== keep) { sel.value = ""; }
  }
  // The memo form shows only once a firm and a matter are picked: a new firm, a new matter in a firm, or an existing matter.
  function showForm() {
    var picked = firmSel.value === "new" || (firmSel.value !== "" && !matterSel.disabled && matterSel.value !== "");
    form.hidden = !picked;
    if (pickFirst) { pickFirst.hidden = picked; }
  }
  function showNew() {
    showForm();
    var nf = firmSel.value === "new";
    if (newFirmBox) { newFirmBox.hidden = !nf; }
    if (newMatterBox) { newMatterBox.hidden = !(nf || (matterSel.value === "new" && !matterSel.disabled)); }
  }
  function setMatter(id) {
    matterId.value = id || "";
  }
  function reload(keepFirm, firmChanged) {
    var mine = ++reloadSeq, keepMatter = firmChanged ? "" : matterSel.value;   // a changed firm always starts at "Choose a matter"
    say("Loading...");
    var url = pickerUrl + (keepFirm ? "?firm=" + encodeURIComponent(keepFirm) : "");
    return getJSON(url).then(function (d) {
      if (mine !== reloadSeq || !d.ok) { if (mine === reloadSeq) { say("Could not load the list. Reload the page."); } return; }
      fillFirms(d.firms, d.firm_id);
      firmId.value = d.firm_id || "";
      fillMatters(d.groups, !!d.firm_id);
      fillChoices(partnerSel, d.partners || [], "No partner");
      fillChoices(clientSel, d.clients || [], "None");
      matterSel.value = keepMatter;   // stays chosen when it is still listed, else back to "Choose a matter"
      if (matterSel.value !== keepMatter || !keepMatter) { setMatter(""); }
      showNew();
      say("");
    }).catch(function () { if (mine === reloadSeq) { say("Could not load the list. Reload the page."); } });
  }

  function textBoxes() { return form.querySelectorAll("input[type=text], textarea"); }
  // Plaintiff type and Defendant type are a drop-down (<name>_choice) plus a Custom box (<name>_custom); together they act as one box.
  var CUSTOM = "__custom__";
  function party(name) {
    var sel = form.elements[name + "_choice"], txt = form.elements[name + "_custom"];
    return sel && txt ? { sel: sel, txt: txt } : null;
  }
  function partyValue(p) { return (p.sel.value === "" || p.sel.value === CUSTOM) ? p.txt.value.trim() : p.sel.value; }
  function setParty(p, value) {
    var listed = Array.prototype.some.call(p.sel.options, function (o) { return o.value === value && value !== CUSTOM; });
    p.sel.value = value === "" ? "" : (listed ? value : CUSTOM);
    p.txt.value = (value !== "" && !listed) ? value : "";
    p.sel.dispatchEvent(new Event("change"));   // does not bubble: shows or hides the Custom box without marking the form changed
  }
  function applyDefaults(fields) {
    var kept = 0, names = {};
    Object.keys(fields).forEach(function (k) { names[k] = true; });
    Array.prototype.forEach.call(textBoxes(), function (box) { if (box.hasAttribute("data-autofilled")) { names[box.name] = true; } });
    ["plaintiff_type", "defendant_type"].forEach(function (name) { var p = party(name); if (p && p.sel.hasAttribute("data-autofilled")) { names[name] = true; } });
    Object.keys(names).forEach(function (name) {
      var p = party(name), box = p ? p.sel : form.elements[name];
      if (!box || box.type === "hidden" || box.type === "checkbox" || box.name === "custom_memo_number") { return; }
      var next = fields[name] || settingsFallback[name] || "", last = box.getAttribute("data-autofilled");
      var current = p ? partyValue(p) : box.value;
      if (current.trim() === "" || (last !== null && current === last)) {
        if (p) { setParty(p, next); } else { box.value = next; }
        if (next) { box.setAttribute("data-autofilled", next); } else { box.removeAttribute("data-autofilled"); }
      } else if (next && current !== next) {
        kept += 1;
      }
    });
    return kept;
  }
  function markAutofilled(names) {
    // The server says which boxes still hold the Settings / matter defaults it wrote (also after a failed save); anything else was typed.
    names.split(/\s+/).forEach(function (name) {
      var p = name && party(name), box = p ? p.sel : name && form.elements[name], value = p ? partyValue(p) : box && box.value;
      if (box && value.trim() !== "" && box.name !== "custom_memo_number") { box.setAttribute("data-autofilled", value); }
    });
  }
  function loadDefaults(id) {
    var mine = ++defaultsSeq;
    say("Loading defaults...");
    return getJSON(defaultsUrl + "?matter=" + encodeURIComponent(id)).then(function (d) {
      if (mine !== defaultsSeq) { return; }
      if (!d.ok) { say(d.message || "Could not load the defaults."); return; }
      settingsFallback = d.fallback || {}; haveFallback = true;
      setMatter(d.matter_id);
      var kept = applyDefaults(d.fields || {});
      if (window.FeesAdditionalDetails) { window.FeesAdditionalDetails.sync(); }
      say("Defaults loaded." + (kept ? " " + kept + " box" + (kept === 1 ? "" : "es") + " you had filled in " + (kept === 1 ? "was" : "were") + " kept." : ""));
    }).catch(function () { if (mine === defaultsSeq) { say("Could not load the defaults."); } });
  }

  if (picker.getAttribute("data-autofilled-fields")) { markAutofilled(picker.getAttribute("data-autofilled-fields")); }
  // New Firm / New Matter: Addressee line 1 starts as the firm's name (the typed New firm name, or the chosen firm), unless you typed
  // your own (D261). Like the other defaults it is replaced only while it still holds what was filled in for you.
  var newFirmName = document.querySelector("[data-new-firm-name]");
  function firmAddressee() {
    var box = form.elements.addressee_line1;
    if (!box) { return; }
    var opt = firmSel.options[firmSel.selectedIndex];
    var name = firmSel.value === "new" ? (newFirmName ? newFirmName.value.trim() : "") : (firmSel.value && opt ? opt.textContent : "");
    var last = box.getAttribute("data-autofilled");
    if (box.value.trim() === "" || (last !== null && box.value === last)) {
      box.value = name;
      if (name) { box.setAttribute("data-autofilled", name); } else { box.removeAttribute("data-autofilled"); }
    }
  }
  if (newFirmName) { newFirmName.addEventListener("input", function () { if (firmSel.value === "new") { firmAddressee(); } }); }
  function useNewDefaults() { defaultsSeq += 1; if (haveFallback) { applyDefaults({}); } firmAddressee(); if (window.FeesAdditionalDetails) { window.FeesAdditionalDetails.sync(); } say(""); }
  firmSel.addEventListener("change", function () {
    firmId.value = firmSel.value;
    if (firmSel.value !== "new") { matterSel.value = ""; setMatter(""); showForm(); reload(firmSel.value, true); return; }   // hidden again until a matter is chosen
    reloadSeq += 1;   // drops a list still loading
    fillMatters([], true);
    matterSel.value = "new";
    fillChoices(partnerSel, [], "No partner");
    fillChoices(clientSel, [], "None");
    setMatter("new");
    showNew();
    useNewDefaults();
  });
  matterSel.addEventListener("change", function () {
    showNew();
    if (matterSel.value === "new") { setMatter("new"); useNewDefaults(); return; }
    if (!matterSel.value) { setMatter(""); say(""); return; }
    setMatter(matterSel.value);
    loadDefaults(matterSel.value);
  });
  showNew();
  // Enter inside the picker must not reload the page and lose what was typed.
  picker.addEventListener("submit", function (e) { e.preventDefault(); });
})();
