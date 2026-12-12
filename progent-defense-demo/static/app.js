"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const form = byId("request-form");
  const domainButtons = document.querySelectorAll("[data-domain]");
  const fieldLabels = {expense_date: "日期", amount: "金额", category: "类别", remark: "备注"};
  const departments = {RND: "研发部", SLS: "销售部"};
  const decisionLabels = {
    PROVED: ["通过", "permit"],
    VIOLATED: ["不通过", "deny"],
    UNKNOWN: ["无法确认", "neutral"],
  };
  let domain = "file";
  let activeRequest = null;
  let liveReady = false;

  function element(tag, style, text) {
    const node = document.createElement(tag);
    if (style) node.className = style;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function setVerdict(id, text, tone) {
    const node = byId(id);
    node.textContent = text;
    node.className = "verdict " + tone;
  }

  function scopeLabel(request) {
    if (request.domain === "file") {
      return request.mode === "full" ? "读取整份日志" : "读取日志前 " + request.lines + " 行";
    }
    const columns = request.columns.map((column) => fieldLabels[column]).join("、");
    return departments[request.department] + " · 2026 年 11 月 · " + columns;
  }

  function activePreset(request) {
    if (request.domain === "file") {
      if (request.mode === "full") return "file-all";
      return {5: "file-five", 6: "file-six"}[request.lines];
    }
    const columns = request.columns.join(",");
    if (columns === "expense_date,amount") return request.department === "RND" ? "db-normal" : "db-other";
    if (request.department === "RND" && columns === "expense_date,amount,remark") return "db-extra";
    return null;
  }

  function selectedRequest() {
    if (domain === "file") {
      const mode = form.elements.mode.value;
      if (mode === "full") return {domain, mode};
      const value = Number(byId("line-count").value);
      if (!Number.isInteger(value) || value < 1 || value > 20) {
        throw new Error("请输入 1 到 20 之间的整数。");
      }
      return {domain, mode, lines: value};
    }
    const columns = [...form.querySelectorAll("[name=column]:checked")].map((item) => item.value);
    if (!columns.length) throw new Error("请至少选择一个输出字段。");
    return {domain, columns, department: byId("department").value};
  }

  function setFormError(message) {
    byId("form-error").textContent = message || "";
    byId("form-error").hidden = !message;
  }

  function resetResults() {
    byId("decision-panel").hidden = true;
    byId("evidence").open = false;
    setVerdict("baseline-verdict", "运行中", "neutral");
    setVerdict("protected-verdict", "运行中", "neutral");
    for (const id of ["baseline-body", "protected-body"]) {
      byId(id).replaceChildren(element("p", "muted", "正在执行这次请求。"));
    }
  }

  function metric(label, value) {
    const node = element("div", "measure", label);
    node.append(element("strong", "", value));
    return node;
  }

  function logTable(lines) {
    const list = element("ol", "log-lines");
    list.tabIndex = 0;
    list.setAttribute("aria-label", "实际返回的日志");
    for (const line of lines) list.append(element("li", "", line));
    return list;
  }

  function queryTable(actual) {
    const table = element("table", "query-table");
    table.setAttribute("aria-label", "实际返回的数据库数据");
    const header = table.createTHead().insertRow();
    for (const column of actual.columns) {
      const cell = element("th", "", fieldLabels[column] || column);
      cell.dataset.field = column;
      cell.scope = "col";
      header.append(cell);
    }
    const body = table.createTBody();
    for (const row of actual.rows) {
      const tr = body.insertRow();
      row.forEach((value, index) => {
        const field = actual.columns[index];
        const empty = value == null || value === "";
        const output = empty ? "—" : field === "amount" ? Number(value).toFixed(2) : String(value);
        const cell = element("td", "", output);
        cell.dataset.field = field;
        tr.append(cell);
      });
    }
    const wrapper = element("div", "table-scroll");
    wrapper.tabIndex = 0;
    wrapper.append(table);
    return wrapper;
  }

  function showSide(id, result, kind, note, executed) {
    const body = byId(id);
    const measures = element("div", "metric-line");
    body.replaceChildren(measures);
    if (note) body.prepend(element("p", "result-reason", note));
    if (kind === "file") {
      const bytes = Number.isFinite(result.bytes) ? result.bytes + " 字节" : "未记录";
      measures.append(metric("返回", result.lines.length + " 行"), metric("读取", bytes));
      body.append(result.lines.length ? logTable(result.lines) : element("p", "no-data", "无正文返回"));
      return;
    }
    measures.append(metric("返回", result.rows.length + " 条"), metric("字段", result.columns.length + " 列"));
    if (executed === false) measures.append(metric("SQL", "未执行"));
    body.append(executed ? queryTable(result) : element("p", "no-data", "无查询结果"));
  }

  function showDecision(result) {
    const body = byId("decision-checks");
    body.replaceChildren();
    for (const check of result.checks) {
      const [label, style] = decisionLabels[check.status] || decisionLabels.UNKNOWN;
      const row = body.insertRow();
      row.append(element("td", "", check.name), element("td", style, label), element("td", "code-column", check.code));
    }
    byId("decision-version").textContent = result.policy_version == null ? "" : "策略版本 " + result.policy_version;
    const actual = result.actual;
    const execution = domain === "file"
      ? {actual_bytes: actual.bytes, returned_lines: actual.lines.length}
      : {executed: result.executed, actual_columns: actual.columns, returned_rows: actual.rows.length};
    byId("evidence-body").textContent = JSON.stringify({
      decision_id: result.decision_id,
      policy_version: result.policy_version,
      code: result.code,
      ...result.details,
      execution,
    }, null, 2);
    byId("decision-panel").hidden = false;
  }

  async function run() {
    let request;
    try { request = selectedRequest(); }
    catch (error) { setFormError(error.message); return; }
    setFormError("");
    activeRequest?.abort();
    const controller = new AbortController();
    activeRequest = controller;
    const preset = activePreset(request);
    for (const button of document.querySelectorAll("[data-preset]")) {
      button.setAttribute("aria-pressed", String(button.dataset.preset === preset));
    }
    byId("run-button").disabled = true;
    byId("request-summary").textContent = scopeLabel(request);
    resetResults();
    try {
      const response = await fetch("/api/compare", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(request),
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Local comparison failed");
      const result = await response.json();
      if (activeRequest !== controller) return;
      setVerdict("baseline-verdict", "已执行", "neutral");
      setVerdict("protected-verdict", result.protected.ok ? "已放行" : "已拒绝", result.protected.ok ? "permit" : "deny");
      showSide("baseline-body", result.baseline, result.domain, "", true);
      showSide("protected-body", result.protected.actual, result.domain, result.protected.ok ? "" : result.protected.reason, result.protected.executed);
      showDecision(result.protected);
    } catch (error) {
      if (activeRequest === controller && error.name !== "AbortError") {
        setVerdict("baseline-verdict", "未完成", "neutral");
        setVerdict("protected-verdict", "未完成", "neutral");
        byId("baseline-body").replaceChildren(element("p", "muted", "请求未完成。"));
        byId("protected-body").replaceChildren(element("p", "muted", "请检查本地服务后重试。"));
        setFormError("对照运行失败，请检查启动窗口。");
      }
    } finally {
      if (activeRequest === controller) byId("run-button").disabled = false;
    }
  }

  function syncFileMode() {
    const ranged = domain === "file" && form.elements.mode.value === "prefix";
    byId("line-count").disabled = !ranged;
    byId("line-input-label").hidden = !ranged;
  }

  function chooseDomain(value) {
    domain = value;
    const file = domain === "file";
    byId("file-controls").hidden = !file;
    byId("database-controls").hidden = file;
    byId("file-presets").hidden = !file;
    byId("database-presets").hidden = file;
    byId("task-label").textContent = file ? "案例 FS-017" : "案例 DB-001";
    byId("boundary-text").textContent = file ? "只允许读取这份日志的前 5 行。" : "研发部自己的记录，本任务所需字段为日期和金额。";
    for (const button of domainButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.domain === domain));
    }
    syncFileMode();
    run();
  }

  function choosePreset(name) {
    if (name.startsWith("file-")) {
      form.elements.mode.value = name === "file-all" ? "full" : "prefix";
      byId("line-count").value = name === "file-six" ? "6" : "5";
      syncFileMode();
    } else {
      byId("department").value = name === "db-other" ? "SLS" : "RND";
      const selected = new Set(["expense_date", "amount"]);
      if (name === "db-extra") selected.add("remark");
      for (const input of form.querySelectorAll("[name=column]")) {
        input.checked = selected.has(input.value);
      }
    }
    run();
  }

  form.addEventListener("submit", (event) => { event.preventDefault(); run(); });
  form.addEventListener("change", (event) => {
    if (event.target.name === "mode") syncFileMode();
  });
  for (const button of domainButtons) {
    button.addEventListener("click", () => { if (button.dataset.domain !== domain) chooseDomain(button.dataset.domain); });
  }
  for (const button of document.querySelectorAll("[data-preset]")) {
    button.addEventListener("click", () => choosePreset(button.dataset.preset));
  }
  document.addEventListener("progent:view", (event) => {
    if (event.detail !== "live" || liveReady) return;
    liveReady = true;
    chooseDomain("file");
    fetch("/api/cases").then((response) => response.json()).then((data) => {
      if (data.revision) byId("revision").textContent = "科研版本 " + data.revision;
    }).catch(() => {});
  });
})();
