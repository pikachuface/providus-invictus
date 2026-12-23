"use strict";

const byId = id => document.getElementById(id);
const links = [...document.querySelectorAll("nav a")];
const search = byId("search");
const sourceLinks = article =>
  [...article.querySelectorAll("[data-source]")];

function filterChanges() {
  const term = search.value.trim().toLowerCase();
  const matches = text => text.toLowerCase().includes(term);
  let count = 0;
  for (const link of links) {
    const article = byId(link.hash.slice(1));
    const found = !term || matches(article.textContent) ||
      sourceLinks(article).some(source =>
        matches(byId(source.dataset.source).textContent)
      );
    link.hidden = !found;
    // Keep the selection so clearing the filter restores its diff.
    if (link.hasAttribute("aria-current")) article.hidden = !found;
    if (found) count++;
  }
  document.querySelector("output").textContent =
    term ? count + " of " + links.length : links.length;
  document.querySelector("nav p").hidden = count > 0;
}

search.addEventListener("input", filterChanges);
search.addEventListener("keydown", event => {
  if (event.key === "Enter") {
    links.find(link => !link.hidden)?.click();
  }
});

function showChange(article) {
  const changed = article.hidden;
  for (const link of links) {
    const view = byId(link.hash.slice(1));
    view.hidden = view !== article;
    if (view.hidden) {
      link.removeAttribute("aria-current");
      continue;
    }
    link.setAttribute("aria-current", "page");
    if (link.hidden) {
      search.value = "";
      filterChanges();
    }
  }

  if (!changed) return;
  const diff = article.querySelector("pre");
  const line = diff.querySelector(".target");
  if (line) {
    diff.scrollTop = line.offsetTop - diff.clientHeight / 2;
  }
  if (location.hash) article.querySelector("h2").focus();
}

function showSource(article, source, canGoBack) {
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
    else location.replace("#" + article.id);
  }

  dialog.oncancel = close;
  dialog.querySelector("button").onclick = close;
}

// Only follow anchors generated for this case. Fragments never
// become selectors, markup or paths to resources.
function navigate(event) {
  document.querySelector("dialog[open]")?.close();
  const target = byId(location.hash.slice(1));
  const article = target?.closest("article") ||
    document.querySelector("article");
  showChange(article);

  const source = target?.querySelector(":scope > .source a");
  // A direct link has no preceding change in the browser history.
  if (source) showSource(article, source, Boolean(event));
}

window.addEventListener("hashchange", navigate);
filterChanges();
navigate();
