// Execute the actual Apps Script handler against a synthetic sheet.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const [data, rows] = JSON.parse(fs.readFileSync(0, "utf8"));
let locked = false;
const headers = {10: "Status", 11: "Request key", 12: "Pre-order requested"};
const sheet = {
  getLastRow: () => rows.length + 1,
  getRange: (start, column) => ({
    getValue: () => headers[column],
    isBlank: () => !headers[column],
    setValue(value) {
      assert.ok(locked);
      if (start === 1) headers[column] = value;
      else rows[start - 2][column - 1] = value;
    },
    getValues: () => rows
  }),
  appendRow(row) {
    assert.ok(locked);
    rows.push(row);
  }
};
const context = {
  Utilities: {
    base64Encode: value => value,
    DigestAlgorithm: {SHA_256: "sha256"},
    computeDigest: (algorithm, value) => value
  },
  event: {postData: {contents: JSON.stringify(data)}},
  ContentService: {
    MimeType: {JSON: "json"},
    createTextOutput: text => ({setMimeType: () => text})
  },
  PropertiesService: {getScriptProperties: () => ({getProperty: () => "offline"})},
  LockService: {getScriptLock: () => ({
    tryLock() { locked = true; return true; },
    releaseLock() { locked = false; }
  })},
  SpreadsheetApp: {openById: () => ({getSheetByName: () => sheet}), flush() {}}
};
const reply = vm.runInNewContext(fs.readFileSync("waitlist.gs", "utf8") + "\ndoPost(event)", context);
assert.equal(locked, false);
console.log(JSON.stringify({reply, rows}));
