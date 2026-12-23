"use strict";

const byId = id => document.getElementById(id);
const search = byId("search");
const tabs = document.querySelectorAll(".views a");
const articles = document.querySelectorAll("article");
let links = [];
let current;

function filterView() {
  const term = search.value.trim().toLowerCase();
  const matches = text => text.toLowerCase().includes(term);
  let count = 0;
  for (const link of links) {
    const item = byId(link.hash.slice(1));
    const sources = [...item.querySelectorAll("[data-source]")];
    const found = !term || matches(item.textContent) ||
      sources.some(source =>
        matches(byId(source.dataset.source).textContent)
      );
    link.hidden = !found;
    // Keep the selection so clearing the filter restores its diff.
    const otherChange = current === "changes" &&
      !link.hasAttribute("aria-current");
    item.hidden = !found || otherChange;
    if (found) count++;
  }
  document.querySelector("output").textContent =
    term ? count + " of " + links.length : links.length;
  document.querySelector("nav p").hidden = !term || count > 0;
}

search.addEventListener("input", filterView);
search.addEventListener("keydown", event => {
  if (event.key === "Enter") {
    links.find(link => !link.hidden)?.click();
  }
});

function showView(article, item) {
  const changed = article.hidden;
  const view = article.dataset.view;
  if (current !== view) {
    current = view;
    search.value = "";
    for (const tab of tabs) {
      const active = tab.dataset.view === view;
      const list = byId(tab.dataset.view + "-list");
      list.hidden = !active;
      if (active) {
        links = [...list.querySelectorAll("a")];
        tab.setAttribute("aria-current", "page");
      } else {
        tab.removeAttribute("aria-current");
      }
    }
  }

  for (const page of articles) page.hidden = page !== article;
  for (const link of links) {
    if (link.hash.slice(1) === item.id) {
      link.setAttribute("aria-current", "location");
      if (link.hidden) search.value = "";
    } else {
      link.removeAttribute("aria-current");
    }
  }
  filterView();

  if (!changed || view !== "changes") return;
  const diff = article.querySelector("pre");
  const line = diff.querySelector(".target");
  if (line) {
    diff.scrollTop = line.offsetTop - diff.clientHeight / 2;
  }
}

function showSource(item, source, canGoBack) {
  const copies = source.closest("details");
  if (copies) copies.open = true;
  const dialog = byId(source.dataset.source);
  source.focus({preventScroll: true});
  dialog.showModal();
  const text = dialog.querySelector(".text");
  const mark = text.querySelector("mark");
  text.scrollTop = mark ? mark.offsetTop - text.clientHeight / 3 : 0;

  function close(event) {
    event.preventDefault();
    if (canGoBack) history.back();
    else location.replace("#" + item.id);
  }

  dialog.oncancel = close;
  dialog.querySelector("button").onclick = close;
}

// Only follow anchors generated for this case. Fragments never
// become selectors, markup or paths to resources.
function navigate(event) {
  const opened = document.querySelector("dialog[open]");
  opened?.close();
  const target = byId(location.hash.slice(1));
  const article = target?.closest("article") || articles[0];
  const item = target?.closest(".entry") || article;
  showView(article, item);

  // A direct link has no preceding change in the browser history.
  if (target?.dataset.source) {
    showSource(item, target, Boolean(event));
  } else if (!opened && location.hash) {
    const heading = article.querySelector("h2");
    const focus = item === article ? heading : item;
    focus.focus({preventScroll: true});
    focus.scrollIntoView({block: "start"});
  }
}

window.addEventListener("hashchange", navigate);
navigate();
