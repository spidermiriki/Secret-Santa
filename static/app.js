/* Petites interactions : listes de lignes (participants, idées de wishlist),
   copie du lien, confirmations. */
(function () {
  "use strict";

  var rows = document.querySelector("[data-rows]");
  var addButton = document.querySelector("[data-add-row]");

  if (rows && addButton) {
    var maxRows = parseInt(rows.getAttribute("data-max"), 10) || 50;

    var addRow = function () {
      var all = rows.querySelectorAll("[data-row]");
      if (all.length >= maxRows) return;
      var row = all[all.length - 1].cloneNode(true);
      row.querySelectorAll("input").forEach(function (input) { input.value = ""; });
      rows.appendChild(row);
      row.querySelector("input").focus();
      addButton.disabled = all.length + 1 >= maxRows;
    };
    addButton.addEventListener("click", addRow);

    // Dans une liste d'idées, Entrée ajoute une ligne au lieu d'envoyer le formulaire.
    if (rows.hasAttribute("data-enter-adds")) {
      rows.addEventListener("keydown", function (event) {
        if (event.key !== "Enter" || event.target.tagName !== "INPUT") return;
        event.preventDefault();
        var all = rows.querySelectorAll("[data-row]");
        var current = event.target.closest("[data-row]");
        if (current === all[all.length - 1] && event.target.value.trim()) addRow();
        else if (current !== all[all.length - 1]) current.nextElementSibling.querySelector("input").focus();
      });
    }

    rows.addEventListener("click", function (event) {
      var button = event.target.closest("[data-remove-row]");
      if (!button) return;
      var row = button.closest("[data-row]");
      if (rows.querySelectorAll("[data-row]").length > 1) {
        row.remove();
      } else {
        row.querySelectorAll("input").forEach(function (input) { input.value = ""; });
      }
      addButton.disabled = rows.querySelectorAll("[data-row]").length >= maxRows;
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
