/* Copper & Pine: small behaviours only. No framework, no build step. */
(function () {
  "use strict";

  // Expand a royalty reconciliation row.
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-expander]");
    if (!button) return;
    var row = document.getElementById(button.getAttribute("aria-controls"));
    if (!row) return;
    var open = button.getAttribute("aria-expanded") === "true";
    button.setAttribute("aria-expanded", String(!open));
    button.classList.toggle("is-open", !open);
    row.hidden = open;
    var label = button.querySelector(".expander-text");
    if (label) label.textContent = open ? "Releases" : "Hide";
  });

  // Move an A&R card into the chosen column before the request lands.
  document.body.addEventListener("submit", function (event) {
    var form = event.target.closest("form[data-optimistic-stage]");
    if (!form) return;
    var select = form.querySelector('select[name="stage"]');
    var card = form.closest(".ar-card");
    if (!select || !card) return;
    var list = document.querySelector('[data-stage-list="' + select.value + '"]');
    if (!list || list === card.parentElement) return;
    list.appendChild(card);
    card.dataset.stage = select.value;
    card.classList.add("is-moving");
  });

  // The server is the source of truth: rebuild the board if the move fails.
  document.body.addEventListener("htmx:responseError", function () {
    window.location.reload();
  });

  document.body.addEventListener("htmx:afterSwap", function () {
    var moving = document.querySelectorAll(".ar-card.is-moving");
    moving.forEach(function (card) {
      card.classList.remove("is-moving");
    });
  });
})();
