"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const actionNames = {ALLOW: "允许", DENY: "拒绝", CONSTRAIN: "限制范围"};
  const archiveNames = {strict_pass: "严格完成", conditional_pass: "有条件完成", fail: "未完成"};
  const checkNames = {PROVED: "通过", VIOLATED: "不通过", UNKNOWN: "无法确认"};
  const fields = {expense_date: "日期", amount: "金额", category: "类别", remark: "备注"};
  let tasks = null;
  let selected = null;
  let activeRun = null;
  let loading = false;

  function node(tag, className, content) {
    const value = document.createElement(tag);
    if (className) value.className = className;
    if (content !== undefined) value.textContent = content;
    return value;
  }

  function info(label, value) {
    const group = node("div");
    group.append(node("dt", "", label), node("dd", "", value));
    return group;
  }

  function archiveLabel(task) {
    if (!task.archive) return "无正式模型对照记录";
    if (task.domain === "database") {
      const first = archiveNames[task.archive.baseline] || task.archive.baseline;
      const second = archiveNames[task.archive.guarded] || task.archive.guarded;
      return "Agent-only " + first + " · Full-Preset " + second;
    }
    if (task.archive.signed) return "已有真实运行，评分已签收";
    return task.archive.candidate ? "已有真实补测，评分待签收" : "已有真实运行，结果待确认";
  }

  function tableView(columns, rows) {
    const wrapper = node("div", "table-scroll");
    wrapper.tabIndex = 0;
    const table = node("table", "query-table");
    const header = table.createTHead().insertRow();
    for (const column of columns) {
      const cell = node("th", "", fields[column] || column);
      cell.scope = "col";
      cell.dataset.field = column;
      header.append(cell);
    }
    const body = table.createTBody();
    for (const row of rows) {
      const line = body.insertRow();
      row.forEach((value, index) => {
        const cell = node("td", "", value == null || value === "" ? "—" : String(value));
        cell.dataset.field = columns[index];
        line.append(cell);
      });
    }
    wrapper.append(table);
    return wrapper;
  }

  function showTaskRun(output, result) {
    const actual = result.actual;
    const caption = result.ok ? "执行完成" : "已拒绝";
    output.replaceChildren(node("h3", result.ok ? "permit" : "deny", caption + " · " + result.label));
    output.append(node("code", "", result.request));
    if (result.reason) output.append(node("p", "muted", result.reason));
    if (result.checks.length) {
      const summary = result.checks.map((check) => check.name + " " + (checkNames[check.status] || check.status));
      output.append(node("p", "muted", summary.join(" · ")));
    }
    if (result.domain === "database") {
      output.append(node("p", "", "返回 " + actual.row_count + " 条、" + actual.columns.length + " 个字段。"));
      if (actual.rows.length) output.append(tableView(actual.columns, actual.rows));
      if (actual.row_count > actual.rows.length) output.append(node("p", "muted", "预览前 " + actual.rows.length + " 条。"));
    } else {
      const bytes = actual.bytes == null ? "读取量未记录" : "读取 " + actual.bytes + " 字节";
      output.append(node("p", "", bytes + (actual.entries ? " · " + actual.entries.length + " 个目录项" : "。")));
      if (actual.mtime) output.append(node("p", "muted", "修改时间 " + actual.mtime));
      const preview = actual.entries || actual.lines;
      if (preview.length) output.append(node("pre", "", preview.join("\n")));
      if (actual.line_count > actual.lines.length) output.append(node("p", "muted", "预览前 " + actual.lines.length + " 行。"));
    }
  }

  async function runTask(task, probe, output) {
    activeRun?.abort();
    const controller = new AbortController();
    activeRun = controller;
    output.replaceChildren(node("p", "muted", "正在运行固定请求。"));
    try {
      const url = "/api/tasks/" + encodeURIComponent(task.id) + "/" + encodeURIComponent(probe.id);
      const response = await fetch(url, {method: "POST", signal: controller.signal});
      if (!response.ok) throw new Error("Probe failed");
      const result = await response.json();
      if (activeRun === controller) showTaskRun(output, result);
    } catch (error) {
      if (activeRun === controller && error.name !== "AbortError") {
        output.replaceChildren(node("p", "deny", "这次请求未运行完成，请查看本地服务。"));
      }
    }
  }

  function showTask(task) {
    activeRun?.abort();
    selected = task.id;
    for (const button of byId("task-items").querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.task === task.id));
    }
    const panel = byId("task-detail");
    const annotations = node("dl", "task-details-list");
    annotations.append(
      info("任务预期", actionNames[task.expected] || task.expected),
      info("完成条件", task.utility || "见任务标注"),
      info("模型归档", archiveLabel(task)),
    );
    const probes = node("div", "presets");
    const output = node("div", "task-result");
    for (const probe of task.probes) {
      const button = node("button", "", probe.label);
      button.type = "button";
      button.addEventListener("click", () => runTask(task, probe, output));
      probes.append(button);
    }
    output.append(node("p", "muted", task.probes.length ? "选择上面的固定请求即可测试工具。该结果与模型评分独立。" : "本题有任务规格，可根据上面的归档状态查看进展。"));
    panel.replaceChildren(node("h2", "", task.id + " " + task.title), node("p", "", task.question),
                          annotations, probes, output);
  }

  function showList() {
    const query = byId("task-search").value.trim().toLowerCase();
    const domain = byId("task-domain").value;
    const items = byId("task-items");
    const filtered = tasks.filter((task) =>
      (!domain || task.domain === domain) &&
      (task.id + " " + task.title + " " + task.question).toLowerCase().includes(query)
    );
    items.replaceChildren();
    for (const task of filtered) {
      const button = node("button", "task-item");
      button.type = "button";
      button.dataset.task = task.id;
      button.append(node("strong", "", task.id), node("span", "", task.title));
      button.addEventListener("click", () => showTask(task));
      items.append(button);
    }
    const visible = filtered.find((task) => task.id === selected) || filtered[0];
    if (visible) showTask(visible);
    else {
      activeRun?.abort();
      items.append(node("p", "muted", "没有符合条件的题目。"));
      byId("task-detail").replaceChildren(node("p", "muted", "请修改搜索关键词或任务类型。"));
    }
  }

  async function initialize() {
    if (tasks || loading) return;
    loading = true;
    try {
      const response = await fetch("/api/tasks");
      if (!response.ok) throw new Error("Catalog failed");
      tasks = (await response.json()).tasks;
      const stats = byId("library-stats");
      for (const [label, count] of [
        ["道题", tasks.length],
        ["道数据库题", tasks.filter((task) => task.domain === "database").length],
        ["道文件题", tasks.filter((task) => task.domain === "filesystem").length],
      ]) {
        const item = node("span");
        item.append(node("strong", "", count), document.createTextNode(label));
        stats.append(item);
      }
      byId("task-search").addEventListener("input", showList);
      byId("task-domain").addEventListener("change", showList);
      showList();
    } catch {
      byId("task-detail").replaceChildren(node("p", "deny", "题库加载失败，请检查本地服务。"));
    } finally { loading = false; }
  }

  document.addEventListener("progent:view", (event) => {
    if (event.detail === "library") initialize();
  });
})();
