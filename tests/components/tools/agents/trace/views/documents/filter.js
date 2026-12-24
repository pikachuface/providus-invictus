"use strict";

// Run the report's own input handler against two synthetic changes.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

function element(id, view, textContent) {
  return {
    id, textContent, hidden: true, hash: "#" + id,
    dataset: {view},
    querySelectorAll: () => [],
    querySelector: selector => ({
      pre: {querySelector: () => null},
      h2: {focus() {}, scrollIntoView() {}},
    })[selector],
    closest(name) { return name === "article" ? this : null; },
    setAttribute(name, value) { this[name] = value; },
    removeAttribute(name) { delete this[name]; },
    hasAttribute(name) { return name in this; },
  };
}

const first = element("change-1", "changes", "shipping.py");
const second = element("change-2", "changes", "returns.py");
const links = [element(first.id), element(second.id)];
const activity = element("activity", "activity");
const tabs = [
  element(first.id, "changes"),
  element("activity", "activity"),
];
const search = {
  value: "",
  addEventListener(event, handler) { this[event] = handler; },
};
const ids = {
  search, activity, [first.id]: first, [second.id]: second,
  "changes-list": {querySelectorAll: () => links},
  "activity-list": {querySelectorAll: () => []},
};
const output = {};
const empty = {};
const elements = {"nav p": empty, output};
const document = {
  getElementById: id => ids[id],
  querySelectorAll: name =>
    name === ".views a" ? tabs : [first, second, activity],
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

search.value = "absent";
search.input();
location.hash = "#activity";
window.hashchange({});
assert(!activity.hidden && second.hidden && !search.value);

location.hash = links[1].hash;
window.hashchange({});
assert(activity.hidden && !second.hidden && !links[1].hidden);
