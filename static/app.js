/* Petites interactions : lignes de participants, copie du lien, confirmations. */
(function () {
  "use strict";

  var rows = document.querySelector("[data-rows]");
  var addButton = document.querySelector("[data-add-row]");
  var MAX_ROWS = 50;

  if (rows && addButton) {
    addButton.addEventListener("click", function () {
      var all = rows.querySelectorAll("[data-row]");
      if (all.length >= MAX_ROWS) return;
      var row = all[all.length - 1].cloneNode(true);
      row.querySelectorAll("input").forEach(function (input) { input.value = ""; });
      rows.appendChild(row);
      row.querySelector("input").focus();
    });

    rows.addEventListener("click", function (event) {
      var button = event.target.closest("[data-remove-row]");
      if (!button) return;
      var row = button.closest("[data-row]");
      if (rows.querySelectorAll("[data-row]").length > 1) {
        row.remove();
      } else {
        row.querySelectorAll("input").forEach(function (input) { input.value = ""; });
      }
    });
  }

  var copyButton = document.querySelector("[data-copy]");
  var copySource = document.querySelector("[data-copy-source]");
  if (copyButton && copySource) {
    copyButton.addEventListener("click", function () {
      var label = copyButton.querySelector("span") || copyButton;
      var done = function () {
        label.textContent = "Copié !";
        setTimeout(function () { label.textContent = "Copier"; }, 2000);
      };
      if (navigator.clipboard) {
        navigator.clipboard.writeText(copySource.value).then(done, function () {
          copySource.select();
        });
      } else {
        copySource.select();
        document.execCommand("copy");
        done();
      }
    });
  }

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) event.preventDefault();
    });
  });
})();
