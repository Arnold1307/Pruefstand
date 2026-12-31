const SEVERITY_LABELS = { critical: "Kritisch", high: "Hoch", medium: "Mittel", low: "Niedrig", info: "Info" };
const CATEGORY_LABELS = { functional: "Fachlichkeit", bug: "Fehler", security: "Sicherheit", tests: "Tests", architecture: "Architektur", other: "Sonstiges" };
const $ = (id) => document.getElementById(id);
let currentReport = null;
let feedback = new Map();

function validateReport(report, allowMissingConfidence = false) {
  if (!report || typeof report !== "object" || Array.isArray(report)) throw new Error("Der Bericht muss ein JSON-Objekt sein.");
  const fields = ["schema_version", "project", "commit_sha", "rule_version", "findings"];
  if (Object.keys(report).some((key) => !fields.includes(key)) || fields.some((key) => !(key in report))) throw new Error("Der Bericht enthält unbekannte oder fehlende Felder.");
  if (report.schema_version !== 2 || typeof report.project !== "string" || !report.project.trim() || report.project.trim().length > 8000 || typeof report.rule_version !== "string" || !report.rule_version.trim() || report.rule_version.trim().length > 8000) throw new Error("Schema-Version, Projekt oder Regelversion ist ungültig.");
  if (typeof report.commit_sha !== "string" || !/^[a-f0-9]{7,64}$/i.test(report.commit_sha.trim())) throw new Error("Commit-SHA ist ungültig.");
  if (!Array.isArray(report.findings) || report.findings.length > 500) throw new Error("Befundliste ist ungültig oder überschreitet 500 Einträge.");
  const ids = new Set();
  for (const [index, finding] of report.findings.entries()) {
    const required = ["id", "rule_id", "file", "line", "category", "severity", "confidence", "title", "explanation", "evidence", "status"];
    if (!finding || typeof finding !== "object" || Array.isArray(finding) || Object.keys(finding).some((key) => !required.includes(key)) || required.some((key) => !(key in finding))) throw new Error(`Befund ${index + 1}: Felder sind ungültig.`);
    if (required.filter((key) => !["line", "confidence"].includes(key)).some((key) => typeof finding[key] !== "string" || finding[key].trim().length > 8000 || (key !== "evidence" && !finding[key].trim()))) throw new Error(`Befund ${index + 1}: Textfelder sind ungültig.`);
    if (ids.has(finding.id.trim())) throw new Error(`Befund ${index + 1}: ID ist doppelt vorhanden.`);
    ids.add(finding.id.trim());
    if (finding.line !== null && (!Number.isInteger(finding.line) || finding.line < 1)) throw new Error(`Befund ${index + 1}: Zeilennummer ungültig.`);
    if (!(allowMissingConfidence && finding.confidence === null) && (!Number.isFinite(finding.confidence) || finding.confidence < 0 || finding.confidence > 1)) throw new Error(`Befund ${index + 1}: Konfidenz ungültig.`);
    if (!Object.hasOwn(SEVERITY_LABELS, finding.severity) || !Object.hasOwn(CATEGORY_LABELS, finding.category) || !["open", "accepted", "dismissed", "resolved"].includes(finding.status)) throw new Error(`Befund ${index + 1}: Klassifikation ungültig.`);
  }
  report.project = report.project.trim();
  report.commit_sha = report.commit_sha.trim().toLowerCase();
  report.rule_version = report.rule_version.trim();
  for (const finding of report.findings) {
    for (const key of ["id", "rule_id", "file", "category", "severity", "title", "explanation", "evidence", "status"]) finding[key] = finding[key].trim();
  }
  return report;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFinding(finding) {
  const card = el("article", "finding");
  card.dataset.findingId = finding.id;
  const top = el("div", "finding-top");
  top.append(el("span", `severity ${finding.severity}`, SEVERITY_LABELS[finding.severity]));
  top.append(el("span", "category", CATEGORY_LABELS[finding.category]));
  let provenance = "Regel";
  if (finding.rule_id.startsWith("PS-SECRET") || finding.rule_id.toLowerCase().includes("secret")) provenance = "Secret-Scan";
  else if (finding.rule_id.startsWith("layer-") || finding.rule_id.startsWith("import-") || finding.category === "architecture") provenance = "Architektur";
  else if (finding.rule_id.startsWith("spec-")) provenance = "Akzeptanzkriterium";
  else if (finding.id.startsWith("SARIF-")) provenance = "Externer Scanner";
  top.append(el("span", "provenance", provenance));
  const confidence = el("span", "confidence", finding.confidence === null ? "Einschätzung nicht angegeben" : `Einschätzung ${Math.round(finding.confidence * 100)}%`);
  if (finding.confidence !== null) confidence.title = "Die Prozentangabe ist nicht als Trefferwahrscheinlichkeit kalibriert.";
  top.append(confidence, el("span", "status open", "Offen"));
  card.append(top, el("h3", "", finding.title), el("p", "", finding.explanation));
  const meta = el("div", "finding-meta");
  meta.append(el("code", "", finding.line === null ? finding.file : `${finding.file}:${finding.line}`), el("span", "", `Regel-ID ${finding.rule_id}`), el("span", "", `Befund-ID ${finding.id}`));
  card.append(meta);
  if (finding.evidence) {
    const details = el("details", "evidence");
    details.append(el("summary", "", "Beleg anzeigen"));
    details.append(el("div", "", finding.evidence));
    card.append(details);
  }
  const saved = feedback.get(finding.id) || { decision: "", rationale: "" };
  const controls = el("div", "finding-feedback");
  const decisionLabel = el("label", "", "Deine Einschätzung");
  const decision = el("select");
  decision.id = `decision-${finding.id}`;
  decision.dataset.feedbackField = "decision";
  decision.append(new Option("Noch nicht bewertet", ""), new Option("Hilfreich", "helpful"),
    new Option("Falsch-Positiv", "false_positive"), new Option("Unklar / mehr Kontext nötig", "unclear"));
  decision.value = saved.decision;
  decisionLabel.htmlFor = decision.id;
  decisionLabel.append(decision);
  const rationaleLabel = el("label", "", "Begründung (bei Falsch-Positiv oder Unklar erforderlich)");
  const rationale = el("textarea");
  rationale.dataset.feedbackField = "rationale";
  rationale.maxLength = 2000;
  rationale.value = saved.rationale;
  rationaleLabel.append(rationale);
  controls.append(decisionLabel, rationaleLabel);
  card.append(controls);
  return card;
}

function drawFindings() {
  const severity = $("severity-filter").value;
  const category = $("category-filter").value;
  const query = $("finding-search").value.trim().toLocaleLowerCase("de");
  const severityOrder = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
  const items = currentReport.findings.filter((item) => {
    const searchable = [item.title, item.explanation, item.file, item.rule_id, item.id].join(" ").toLocaleLowerCase("de");
    return item.status === "open" && (severity === "all" || item.severity === severity)
      && (category === "all" || item.category === category) && (!query || searchable.includes(query));
  }).sort((left, right) => severityOrder[left.severity] - severityOrder[right.severity]);
  const list = $("finding-list");
  list.replaceChildren(...items.map(renderFinding));
  $("result-count").textContent = String(items.length);
  $("empty-findings").hidden = items.length !== 0;
  const hasOpenFindings = currentReport.findings.some((item) => item.status === "open");
  $("empty-findings-message").textContent = hasOpenFindings ? "Keine Befunde für diesen Filter." : "Der Bericht enthält keine offenen Befunde.";
  $("reset-filters").hidden = !hasOpenFindings || (severity === "all" && category === "all" && !query);
}

function convertSarifToReport(sarif) {
  const run = sarif.runs?.[0] || {};
  const toolName = run.tool?.driver?.name || "SARIF-Import";
  const ruleVersion = run.tool?.driver?.semanticVersion || "sarif-2.1.0";
  const findings = [];
  const results = run.results || [];
  for (const [idx, res] of results.entries()) {
    const loc = res.locations?.[0]?.physicalLocation || {};
    const file = loc.artifactLocation?.uri || "unbekannt";
    const line = Number.isInteger(loc.region?.startLine) && loc.region.startLine > 0 ? loc.region.startLine : null;
    const ruleId = (res.ruleId || `rule-${idx + 1}`).trim();
    const level = res.level || "warning";
    let severity = "medium";
    if (level === "error") severity = "high";
    else if (level === "note") severity = "low";

    const cat = res.properties?.category;
    const category = ["functional", "bug", "security", "tests", "architecture", "other"].includes(cat) ? cat : "security";
    if (res.properties?.severity && ["critical", "high", "medium", "low", "info"].includes(res.properties.severity)) {
      severity = res.properties.severity;
    }

    const rawText = res.message?.text || `Befund ${idx + 1}`;
    const title = rawText.split("\n")[0].trim().slice(0, 150) || `Befund ${idx + 1}`;
    const explanation = rawText.trim().slice(0, 4000);
    const evidence = (loc.region?.snippet?.text || "").trim().slice(0, 4000);

    findings.push({
      id: `SARIF-${idx + 1}`,
      rule_id: ruleId.slice(0, 100),
      file: file.slice(0, 500),
      line: line,
      category: category,
      severity: severity,
      confidence: null,
      title: title,
      explanation: explanation,
      evidence: evidence,
      status: "open",
    });
  }

  return {
    schema_version: 2,
    project: (run.automationDetails?.id || toolName).replace(/[^a-zA-Z0-9_\-\.\/]/g, "").slice(0, 200) || "sarif-import",
    commit_sha: "0000000000000000000000000000000000000000",
    rule_version: ruleVersion.slice(0, 100),
    findings: findings,
  };
}

// Accept `pruefstand-agent --format json review` or SARIF 2.1.0 output: its "report" field is a schema-v2 report.
function unwrapAgentResult(raw) {
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    if (raw.tool === "review" && raw.report && typeof raw.report === "object" && !Array.isArray(raw.report)) {
      return raw.report;
    }
    if (raw.version === "2.1.0" && Array.isArray(raw.runs)) {
      return convertSarifToReport(raw);
    }
  }
  return raw;
}

function showReport(raw, isSample = false) {
  try {
    const isSarif = raw && raw.version === "2.1.0" && Array.isArray(raw.runs);
    currentReport = validateReport(unwrapAgentResult(raw), isSarif);
    feedback = new Map();
    $("export-feedback").disabled = true;
    $("feedback-message").textContent = "";
    $("sample-notice").hidden = !isSample;
    const open = currentReport.findings.filter((item) => item.status === "open");
    $("project-name").textContent = currentReport.project;
    $("commit-sha").textContent = currentReport.commit_sha.slice(0, 12);
    $("rule-version").textContent = currentReport.rule_version;
    $("total-count").textContent = String(open.length);
    $("critical-count").textContent = String(open.filter((item) => item.severity === "critical").length);
    $("high-count").textContent = String(open.filter((item) => item.severity === "high").length);
    $("report").hidden = false;
    $("message").hidden = true;
    drawFindings();
  } catch (error) {
    currentReport = null;
    $("sample-notice").hidden = true;
    $("report").hidden = true;
    $("message").hidden = false;
    $("message").className = "message error";
    $("message").textContent = error.message;
  }
}

$("report-file").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  $("file-name").textContent = file.name;
  if (file.size > 2_000_000) { currentReport = null; $("report").hidden = true; $("sample-notice").hidden = true; $("message").hidden = false; $("message").className = "message error"; $("message").textContent = "Datei ist größer als 2 MB."; return; }
  try { showReport(JSON.parse(await file.text())); }
  catch { currentReport = null; $("report").hidden = true; $("sample-notice").hidden = true; $("message").hidden = false; $("message").className = "message error"; $("message").textContent = "Datei konnte nicht als JSON gelesen werden."; }
});

$("choose-file").addEventListener("click", () => $("report-file").click());
$("sample-button").addEventListener("click", () => showReport({
  schema_version: 2, project: "versicherung/claims-api", commit_sha: "6dc7a031c983ea5d", rule_version: "2026.10",
  findings: [
    { id: "PS-184", rule_id: "claim-empty-number", file: "src/claims/ClaimService.java", line: 87, category: "bug", severity: "high", confidence: 0.94, title: "Fehler bei leerer Schadennummer", explanation: "Der Datenbankaufruf wird auch bei einer leeren Schadennummer ausgeführt. Dadurch kann eine nicht zugeordnete Schadenmeldung gespeichert werden.", evidence: "Der Test `ClaimServiceTest.emptyClaimNumber` schlägt mit dem aktuellen Commit fehl.", status: "open" },
    { id: "PS-185", rule_id: "authorization-check", file: "src/claims/ClaimController.java", line: 42, category: "security", severity: "medium", confidence: 0.82, title: "Berechtigungsprüfung fehlt am Detail-Endpunkt", explanation: "Der Endpunkt lädt den Schaden anhand seiner ID. Im gezeigten Pfad ist keine Prüfung auf die Berechtigung des angemeldeten Sachbearbeiters sichtbar.", evidence: "Manueller Nachweis erforderlich: Prüfen, ob die Service-Schicht die Objektberechtigung erzwingt.", status: "open" },
    { id: "PS-172", rule_id: "missing-edge-test", file: "src/claims/ClaimMapper.java", line: 21, category: "tests", severity: "low", confidence: 0.66, title: "Randfall für unbekannten Status nicht abgedeckt", explanation: "Für den unbekannten Status fehlt ein erkennbarer Testfall. Das kann bei neuen Statuswerten zu einer stillen Fehlzuordnung führen.", evidence: "Kein Test im bereitgestellten Report gefunden.", status: "open" },
  ],
}, true));

$("severity-filter").addEventListener("change", () => currentReport && drawFindings());
$("category-filter").addEventListener("change", () => currentReport && drawFindings());
$("finding-search").addEventListener("input", () => currentReport && drawFindings());
$("reset-filters").addEventListener("click", () => {
  $("severity-filter").value = "all";
  $("category-filter").value = "all";
  $("finding-search").value = "";
  drawFindings();
  $("finding-search").focus();
});

$("finding-list").addEventListener("input", (event) => {
  const field = event.target.dataset.feedbackField;
  if (!field) return;
  const card = event.target.closest(".finding");
  const id = card.dataset.findingId;
  const decision = card.querySelector('[data-feedback-field="decision"]').value;
  const rationale = card.querySelector('[data-feedback-field="rationale"]').value;
  if (decision) feedback.set(id, { decision, rationale });
  else feedback.delete(id);
  $("export-feedback").disabled = feedback.size === 0;
  $("feedback-message").textContent = "";
});

$("finding-list").addEventListener("change", (event) => {
  if (event.target.dataset.feedbackField === "decision") {
    event.target.dispatchEvent(new Event("input", { bubbles: true }));
  }
});

$("export-feedback").addEventListener("click", () => {
  if (!currentReport || feedback.size === 0) return;
  const reviews = currentReport.findings.flatMap((finding) => {
    const item = feedback.get(finding.id);
    return item ? [{ finding_id: finding.id, decision: item.decision, rationale: item.rationale.trim() }] : [];
  });
  const incomplete = reviews.find((item) => ["false_positive", "unclear"].includes(item.decision) && !item.rationale);
  if (incomplete) {
    $("feedback-message").textContent = `Bitte begründe die Rückmeldung zu ${incomplete.finding_id}.`;
    $(`[data-finding-id="${CSS.escape(incomplete.finding_id)}"] [data-feedback-field="rationale"]`).focus();
    return;
  }
  const artifact = {
    feedback_version: 1,
    source: { project: currentReport.project, commit_sha: currentReport.commit_sha },
    created_at: new Date().toISOString(),
    reviews,
  };
  const url = URL.createObjectURL(new Blob([`${JSON.stringify(artifact, null, 2)}\n`], { type: "application/json" }));
  const link = el("a");
  link.href = url;
  link.download = `pruefstand-feedback-${currentReport.commit_sha.slice(0, 12)}.json`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  $("feedback-message").textContent = `${reviews.length} Rückmeldung(en) als Datei gespeichert.`;
});

window.addEventListener("dragover", (event) => {
  event.preventDefault();
});

window.addEventListener("drop", async (event) => {
  event.preventDefault();
  const file = event.dataTransfer?.files?.[0];
  if (!file) return;
  $("file-name").textContent = file.name;
  if (file.size > 2_000_000) {
    currentReport = null;
    $("report").hidden = true;
    $("sample-notice").hidden = true;
    $("message").hidden = false;
    $("message").className = "message error";
    $("message").textContent = "Datei ist größer als 2 MB.";
    return;
  }
  try {
    showReport(JSON.parse(await file.text()));
  } catch {
    currentReport = null;
    $("report").hidden = true;
    $("sample-notice").hidden = true;
    $("message").hidden = false;
    $("message").className = "message error";
    $("message").textContent = "Datei konnte nicht als JSON gelesen werden.";
  }
});
