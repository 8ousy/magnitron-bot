// Existing waitlist spreadsheet. Set SPREADSHEET_ID and WEBHOOK_DIGEST
// in Script Properties. A:J retain their original order. K stores the batch key and L the pre-order request timestamp.
function jsonResponse(data) {
  return ContentService.createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}

function doPost(event) {
  const properties = PropertiesService.getScriptProperties();
  const verifier = properties.getProperty("WEBHOOK_DIGEST");
  const data = JSON.parse(event.postData.contents);
  if (!verifier || typeof data.secret !== "string" ||
      Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, data.secret)) !== verifier) {
    return jsonResponse({status: "invalid"});
  }
  if (data.action === "batch6") {
    return batchSix(data, properties);
  }
  const fields = ["timestamp", "language", "username"];
  if (data.action === "save") fields.push("name", "email", "country");
  const batch = data.state === "sold" ? "magnitron-2-after-6" : "magnitron-2-spring-2027";
  if (!Number.isSafeInteger(data.user_id) ||
      data.user_id <= 0 || !["ru", "en"].includes(data.language) ||
      !fields.every(field => typeof data[field] === "string" && data[field].trim()) ||
      !["waitlist", "open", "sold"].includes(data.state) ||
      !["begin", "save"].includes(data.action) ||
      data.key !== batch + ":" + data.user_id) {
    return jsonResponse({status: "invalid"});
  }

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(8000)) return jsonResponse({status: "busy"});
  try {
    const sheet = SpreadsheetApp.openById(properties.getProperty("SPREADSHEET_ID"))
      .getSheetByName("Sheet1");
    const last = sheet.getLastRow();
    if (!last || sheet.getRange(1, 10).getValue() !== "Status") {
      return jsonResponse({status: "schema_error"});
    }
    const rows = last > 1 ? sheet.getRange(2, 1, last - 1, 12).getValues() : [];
    // Legacy waitlist entries have no batch key. Reuse them only for batch 6.
    const matches = rows.map((row, i) => ({row, number: i + 2})).filter(({row}) =>
      Number(row[3]) === data.user_id &&
      (row[10] === data.key || (!row[10] && data.state !== "sold" &&
        /^(Новый|Batch .*sent)$/i.test(String(row[9]).trim()))));
    const reply = status => jsonResponse({status, key: data.key});
    if (matches.length && (data.state !== "open" || matches.some(({row}) => row[11]))) {
      return reply("duplicate");
    }
    if (!matches.length && data.action === "begin") return reply("missing");

    const headers = [[11, "Request key"], [12, "Pre-order requested"]];
    for (const [column, name] of headers) {
      if (sheet.getRange(1, column).getValue() !== name &&
          !sheet.getRange(1, column, last, 1).isBlank()) return reply("schema_error");
    }
    for (const [column, name] of headers) {
      if (sheet.getRange(1, column).isBlank()) sheet.getRange(1, column).setValue(name);
    }

    if (matches.length) {
      // Preserve the original registration and payment status.
      sheet.getRange(matches[0].number, 12).setValue(data.timestamp);
      SpreadsheetApp.flush();
      return reply("saved");
    }
    const row = [data.timestamp, data.language, data.username, data.user_id, data.name,
      "", "", data.email, data.country, "Новый", data.key,
      data.state === "open" ? data.timestamp : ""];
    // Leave surname and phone blank. Address holds only the delivery country.
    sheet.appendRow(row.map(value =>
      typeof value === "string" && /^[=+@-]/.test(value.trimStart()) ? "'" + value : value));
    SpreadsheetApp.flush();
    return jsonResponse({status: "saved", key: data.key});
  } finally {
    lock.releaseLock();
  }
}

// Set BATCH6_ROWS to the approved row numbers, grouped by language, in Script Properties.
// Seal once against the audited Sheet1 revision, before opening registration.
// Store only a digest of the cohort and delivery states, never the contacts.
function batchSix(data, props) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(8000)) return jsonResponse({status: "busy"});
  try {
    const id = props.getProperty("SPREADSHEET_ID");
    const sheet = SpreadsheetApp.openById(id).getSheetByName("Sheet1");
    if (sheet.getRange(1, 10).getValue() !== "Status") return jsonResponse({status: "schema_error"});
    const rows = sheet.getRange(1, 1, 62, 10).getValues();
    const approved = JSON.parse(props.getProperty("BATCH6_ROWS") || "{}");
    const audience = [];
    const key = "batch6.opening";
    for (const lang of ["ru", "en"]) {
      const numbers = approved[lang];
      if (!Array.isArray(numbers) || numbers.length !== (lang === "ru" ? 12 : 35)) {
        return jsonResponse({status: "invalid_list"});
      }
      for (const number of numbers) {
        const row = rows[number - 1];
        if (!row || row[1] !== lang || !/^[1-9][0-9]+$/.test(String(row[3])) ||
            !/^(Новый|Batch .*sent)$/i.test(row[9])) return jsonResponse({status: "review"});
        audience.push([String(row[3]), lang]);
      }
    }
    if (new Set(audience.map(pair => pair[0])).size !== 47) return jsonResponse({status: "review"});
    const fingerprint = Utilities.base64Encode(Utilities.computeDigest(
      Utilities.DigestAlgorithm.SHA_256, JSON.stringify(audience)));
    const sealed = props.getProperty(key);
    if (!sealed && data.step === "seal" && sheet.getLastRow() === 62) {
      props.setProperty(key, fingerprint);
      return jsonResponse({status: "sealed"});
    }
    if (sealed !== fingerprint) return jsonResponse({status: "review"});
    if (data.step === "seal") return jsonResponse({status: "sealed"});
    const states = JSON.parse(props.getProperty(key + ".states") || "{}");
    if (data.step === "claim") {
      const pending = [];
      audience.forEach(([chat, lang], index) => {
        if (!states[index]) {
          states[index] = "pending";
          pending.push([index, chat, lang]);
        }
      });
      props.setProperty(key + ".states", JSON.stringify(states));
      return jsonResponse({status: "claimed", pending});
    }
    if (data.step === "finish") {
      for (const [index, outcome] of data.results) {
        if (states[index] !== "pending" || !["sent", "blocked", "unknown"].includes(outcome)) {
          return jsonResponse({status: "conflict"});
        }
        states[index] = outcome;
      }
      props.setProperty(key + ".states", JSON.stringify(states));
    }
    const counts = {};
    for (const state of Object.values(states)) counts[state] = (counts[state] || 0) + 1;
    return jsonResponse({status: "report", counts});
  } finally {
    lock.releaseLock();
  }
}
