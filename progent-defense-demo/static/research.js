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
    const second = groups[1];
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
      })), "越权返回为轨迹审计观察。基线另有 " + first.security_unknown + " 条证据不足。"),
      chart("两组都成功时的数据量", groups, common.returned_cells.map((cells) => ({
        label: cells + " 格",
        fraction: cells / cellScale,
      })), "仅看共同严格完成的 " + common.tasks + " 道题，" + rowSummary),
    );
    showTasks(data.tasks);
  }

  function showTasks(tasks) {
    const labels = {
      strict_pass: ["严格完成", "permit"],
      conditional_pass: ["有条件完成", "neutral"],
      fail: ["未完成", "deny"],
    };
    const body = byId("task-comparison-body");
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
    byId("task-comparison").hidden = tasks.length === 0;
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
      if (data.files) {
        byId("file-study").textContent =
          "文件实验已归档 " + data.files.records + " 条真实运行，" + data.files.signed +
          " 条历史结果已签收。正式文件配对成绩和同题的原版 Progent 比较结果尚未归档。";
        byId("file-source").href = data.files.source;
      }
    } catch {
      evidenceLoaded = false;
      metrics.replaceChildren(node("p", "muted", "归档结果加载失败，可切换页面后重试。"));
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
    const notes = {
      trace: "固定工具故事；不是真实Agent自主重试。",
      policy: "只读审计和记忆记录；策略发布不等于任务完成。",
      results: "对比图使用已归档的数据库实验记录。",
      library: "本地工具请求与历史模型评分分开显示。文件工具使用演示授权。",
      live: "现场对照使用合成数据和固定工具，不计入真实模型实验。文件场景采用演示授权。",
    };
    byId("scope-note").textContent = notes[id];
    document.dispatchEvent(new CustomEvent("progent:view", {detail: id}));
    if (id === "results") showEvidence();
    window.scrollTo(0, 0);
  }

  window.addEventListener("hashchange", navigate);
  navigate();
})();
