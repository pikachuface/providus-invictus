"use strict";

// Run the report's own input handler against two synthetic changes.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

function change(id, textContent) {
  return {
    id, textContent, hidden: true,
    querySelectorAll: () => [],
    querySelector: selector => ({
      pre: {querySelector: () => null},
      h2: {focus() {}},
    })[selector],
    closest() { return this; },
  };
}

const first = change("change-1", "shipping.py");
const second = change("change-2", "returns.py");
const links = [first, second].map(article => ({
  hash: "#" + article.id,
  setAttribute(name, value) { this[name] = value; },
  removeAttribute(name) { delete this[name]; },
  hasAttribute(name) { return name in this; },
}));

const search = {
  value: "",
  addEventListener(event, handler) { this[event] = handler; },
};
const ids = {search, [first.id]: first, [second.id]: second};
const output = {};
const empty = {};
const elements = {article: first, "nav p": empty, output};
const document = {
  getElementById: id => ids[id],
  querySelectorAll: () => links,
  querySelector: name => elements[name],
};
const window = {
  addEventListener(event, handler) { this[event] = handler; },
};
const location = {hash: ""};
const script = readFileSync(0, "utf8");
runInNewContext(script, {document, location, window});
assert(!first.hidden && second.hidden);

search.value = "absent";
search.input();
assert(empty.hidden === false && output.textContent === "0 of 2");
assert(first.hidden && second.hidden, "Stale diff on zero matches");

search.value = "RETURNS";
search.input();
assert(empty.hidden && links[0].hidden && !links[1].hidden);
assert(first.hidden, "A different file matches the filter");

search.value = "";
search.input();
assert(!first.hidden && second.hidden, "Restore the selection");

location.hash = links[1].hash;
window.hashchange({});
search.value = "shipping";
search.input();
assert(second.hidden);
search.value = "";
search.input();
assert(first.hidden && !second.hidden, "Keep the new selection");
