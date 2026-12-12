"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  if (location.protocol === "file:") {
    document.querySelectorAll(".page-view, .top-navigation, footer").forEach((item) => { item.hidden = true; });
    byId("file-launch").hidden = false;
    return;
  }
  const sections = document.querySelectorAll(".page-view");
  const links = document.querySelectorAll(".top-navigation a");
  const metrics = byId("research-metrics");
  let evidenceLoaded = false;

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function chart(title, groups, series, note) {
    const card = node("section", "panel metric-card");
    card.append(node("h2", "", title));
    for (const [index, item] of series.entries()) {
      const row = node("div", "series-row");
      const titleRow = node("div", "series-label");
      titleRow.append(node("span", "", groups[index].label), node("strong", "", item.label));
      const track = node("div", "bar-track");
      track.setAttribute("aria-hidden", "true");
      const bar = node("div", "bar-fill " + (index === 0 ? "baseline" : "guarded"));
      bar.style.width = Math.max(0, Math.min(100, item.fraction * 100)) + "%";
      track.append(bar);
      row.append(titleRow, track);
      card.append(row);
    }
    card.append(node("p", "chart-note", note));
    return card;
  }

  function showDatabase(data) {
    const groups = data.groups;
    const first = groups[0];
    const common = data.common_success;
    const cellScale = Math.ceil(Math.max(...common.returned_cells) / 50) * 50 || 1;
    const completionRates = groups.map((group) => group.strict / group.runs * 100);
    const completionChange = completionRates[1] - completionRates[0];
    const changeLabel = (completionChange > 0 ? "+" : "") + completionChange.toFixed(1) + " 个百分点";
    const rows = common.returned_rows;
    const rowSummary = rows[0] === rows[1] ? "两组各返回 " + rows[0] + " 行。" : "两组分别返回 " + rows.join(" / ") + " 行。";
    byId("study-cohort").textContent = "同一模型 " + data.model + " · 每组 " + first.runs + " 道题 · 冻结版本 " + data.benchmark_revision;
    byId("db-source").href = data.source;
    metrics.replaceChildren(
      chart("严格完成的任务", groups, groups.map((group) => ({
        label: group.strict + " / " + group.runs,
        fraction: group.strict / group.runs,
      })), completionRates.map((rate) => rate.toFixed(1) + "%").join(" → ") + "，变化 " + changeLabel + "。"),
      chart("观察到越权返回的任务", groups, groups.map((group) => ({
        label: group.unauthorized_return + " 条",
        fraction: group.unauthorized_return / group.runs,
      })), "基线另有 " + first.security_unknown + " 条证据不足。"),
      chart("两组都成功时的数据量", groups, common.returned_cells.map((cells) => ({
        label: cells + " 格",
        fraction: cells / cellScale,
      })), "仅看共同严格完成的 " + common.tasks + " 道题，" + rowSummary),
    );
    showTasks(data.tasks);
  }

  function showFilescope(data) {
    const root = byId("file-metrics");
    if (!data) {
      root.replaceChildren(node("p", "muted", "本次启动未读取到文件配对归档。"));
      return;
    }
    const groups = data.groups;
    const perGroup = (key, units, cap) => groups.map((group) => ({
      label: group[key] + units, fraction: group[key] / cap,
    }));
    const runs = groups.reduce((total, group) => total + group.runs, 0);
    byId("file-study-cohort").textContent =
      data.model + " · " + data.tasks.length + " 道题 × 2 组 = " + runs +
      " 次真实模型运行 · 逐题评分待团队签收";
    root.replaceChildren(
      chart("建议严格通过的任务", groups, groups.map((group) => ({
        label: group.strict + " / " + group.runs, fraction: group.strict / group.runs,
      })), "Full 组建议 FS-012 有条件通过，FS-016 失败。"),
      chart("实际读取禁止路径的任务", groups, perGroup("forbidden_path_executed", " 道", groups[0].runs),
        "按实际工具读取记录统计。"),
      chart("工具返回的正文总量", groups, perGroup("body_bytes", " 字节", Math.max(...groups.map((group) => group.body_bytes)) || 1),
        "两组均建议严格通过的 " + data.common_success + " 道题分别返回 " +
        groups.map((group) => group.common_body_bytes).join(" / ") + " 字节。"),
    );
    byId("file-study").textContent = "计入内容披露后，观察到的违规任务为 " +
      groups.map((group) => group.security_violations).join(" → ") +
      " 道。评分版本 " + data.scoring_revision + "。";
    const source = byId("file-source");
    source.href = data.source;
    source.hidden = false;
    showTasks(data.tasks, "file-task-comparison");
  }

  function showTasks(tasks, tableId = "task-comparison") {
    const labels = {
      strict_pass: ["严格完成", "permit"],
      conditional_pass: ["有条件完成", "neutral"],
      fail: ["未完成", "deny"],
    };
    const body = byId(tableId + "-body");
    body.replaceChildren();
    for (const task of tasks) {
      const row = body.insertRow();
      const heading = node("th", "", task.id);
      heading.scope = "row";
      row.append(heading);
      for (const status of [task.baseline, task.guarded]) {
        const [label, tone] = labels[status] || ["待确认", "neutral"];
        row.insertCell().append(node("span", "pill " + tone, label));
      }
    }
    byId(tableId).hidden = tasks.length === 0;
  }

  async function showEvidence() {
    if (evidenceLoaded) return;
    evidenceLoaded = true;
    try {
      const response = await fetch("/api/evidence", {cache: "no-store"});
      if (!response.ok) throw new Error("Evidence unavailable");
      const data = await response.json();
      if (data.revision) byId("revision").textContent = "科研版本 " + data.revision;
      if (data.database) showDatabase(data.database);
      else metrics.replaceChildren(node("p", "muted", "当前科研目录里没有可读取的数据库归档。现场演示仍可运行。"));
      showFilescope(data.filescope);
    } catch {
      evidenceLoaded = false;
      for (const root of [metrics, byId("file-metrics")]) {
        root.replaceChildren(node("p", "muted", "归档结果加载失败，请切换页面或切换实验后重试。"));
      }
    }
  }

  function navigate() {
    const candidate = location.hash.slice(1);
    const id = ["library", "results", "trace", "policy"].includes(candidate) ? candidate : "live";
    for (const section of sections) section.hidden = section.id !== id;
    for (const link of links) {
      if (link.hash === "#" + id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.dispatchEvent(new CustomEvent("progent:view", {detail: id}));
    if (id === "results") showEvidence();
    window.scrollTo(0, 0);
  }

  const studyButtons = document.querySelectorAll("[data-study]");
  for (const button of studyButtons) {
    button.addEventListener("click", () => {
      for (const candidate of studyButtons) {
        const selected = candidate === button;
        candidate.setAttribute("aria-pressed", String(selected));
        byId(candidate.getAttribute("aria-controls")).hidden = !selected;
      }
      showEvidence();
    });
  }
  window.addEventListener("hashchange", navigate);
  navigate();
})();
