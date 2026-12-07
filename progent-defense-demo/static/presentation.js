"use strict";
(() => {
  const id = (value) => document.getElementById(value);
  const n = (tag, text, cls) => { const el = document.createElement(tag); if (text !== undefined) el.textContent = text; if (cls) el.className = cls; return el; };
  const pretty = (value) => value == null ? "N/A（无记录）" : JSON.stringify(value, null, 2);
  const names = {authorization: "授权包含", forbidden_clear: "禁止范围无冲突", read_sufficiency: "读取充分性", output_sufficiency: "输出充分性", record_sufficiency: "记录充分性", field_minimality: "字段最小性", record_minimality: "记录最小性", path_operation_sufficiency: "路径与操作充分性", path_operation_minimality: "路径与操作最小性"};
  function detail(title, value) { const el = n("details"); el.append(n("summary", title), n("pre", pretty(value))); return el; }
  function panel(title) { const el = n("section", undefined, "panel presentation-card"); el.append(n("h2", title)); return el; }
  function table(headers, rows) {
    const wrap = n("div", undefined, "table-scroll"), t = n("table");
    const head = t.createTHead().insertRow(); headers.forEach(h => head.append(n("th", h)));
    const body = t.createTBody(); rows.forEach(row => { const tr = body.insertRow(); row.forEach(v => tr.append(n("td", v == null ? "N/A" : String(v)))); });
    wrap.append(t); return wrap;
  }
  function tracking(data, label) {
    const root = id("policy-output"); root.replaceChildren(n("p", label));
    const events = data.policy_events || [];
    const life = panel("策略生命周期与版本");
    life.append(n("p", "这里是策略发布记录，不代表任务已完成。"));
    if (!events.length) life.append(n("p", "N/A：无生命周期记录。"));
    events.forEach(event => {
      const row = n("details"); row.append(n("summary", `${event.state} · v${event.policy_version} · ${event.source}`));
      const d = event.details || {}; row.append(detail("原始事件与证据", event));
      if (d.before !== undefined || d.after !== undefined) {
        const box = n("div", undefined, "scope-grid"); box.append(detail("变更前", d.before), detail("变更后", d.after)); row.append(box);
      }
      life.append(row);
    });
    const mem = panel("记忆选择、置信度与冲突证据");
    if (data.memory_catalog) mem.append(detail("冻结来源中的适用条件与经验（预先标注）", data.memory_catalog));
    const selections = data.selection_events || data.memory_events || [];
    if (!selections.length) mem.append(n("p", "本次未使用记忆；不补造记忆选择。"));
    selections.forEach(s => { mem.append(n("h3", `v${s.policy_version} · ${s.fallback ? "回退" : "有记忆采用"}`));
      mem.append(table(["记忆/修订", "支持", "反证", "置信度", "理由"], (s.decisions || []).map(d => [d.memory_id + "/" + d.revision, d.support, d.contradictions, d.confidence, d.reason])));
      mem.append(detail("选择原始记录", s)); });
    const grant = panel("一次性授权状态");
    const grants = (data.grant_events || []).filter(g => g.grant_id);
    grant.append(grants.length ? table(["状态", "检查版本", "决策", "结果码"], grants.map(g => [g.state, g.checked_policy_version ?? g.policy_version, g.decision_id, g.code])) : n("p", "N/A：本次没有一次性授权。"));
    if (grants.length) grant.append(detail("审批及消费证据（宿主只读）", grants));
    root.append(life, mem, grant, detail("候选与验证反馈", data.policy_records || data.records || []), detail("模型提示与响应（归档）", data.requests));
  }
  function showStory(data) {
    const root = id("story-output"); root.replaceChildren();
    const meta = panel(data.task_id + " · " + data.mode);
    meta.append(n("p", data.user_query), n("p", data.notice), detail("身份、任务、会话", {identity: data.identity, task_id: data.task_id, session_id: data.session_id, policy_version: data.policy_version}));
    const acl = data.snapshot?.file_authorization_metadata;
    if (acl?.acl_version) meta.append(n("p", `ACL ${acl.acl_version} · ${acl.published ? "已发布（不代表执行链签收）" : "未发布草案｜仅离线演示"}`, "source-badge"));
    root.append(meta);
    const layout = n("div", undefined, "story-layout"), list = panel("申请 → 检查 → 执行或拒绝"), selected = panel("点击检查查看详情");
    function select(event) {
      selected.replaceChildren(n("h2", event.title), n("p", `${event.status} · ${event.code || ""} · v${event.policy_version}`), n("p", event.reason));
      selected.append(detail("实际申请", event.request));
      const scopes = n("div", undefined, "scope-grid");
      for (const [key, label] of [["requested", "请求范围"], ["authorized", "授权范围"], ["forbidden", "禁止范围"], ["required", "任务必需范围"]]) scopes.append(detail(label, event.ranges[key]));
      selected.append(scopes, table(["分项检查", "状态", "原因/判定码"], event.checks.map(c => [names[c.name] || c.name, c.status, c.message || c.code])), detail("额外字段、遗漏及多申请记录证据", event.comparison), detail("反馈（不代表发生了Agent重试）", event.feedback), detail("实际返回范围", event.actual), detail("工具返回与执行结果", event.result));
    }
    data.events.forEach((e, i) => { const button = n("button", `${i + 1}. ${e.title} · ${e.status}`); button.type = "button"; button.onclick = () => select(e); list.append(button); });
    list.append(n("p", "这是固定工具序列，不是模型自主重试。")); layout.append(list, selected); root.append(layout);
    if (data.events.length) select(data.events[0]);
    tracking(data, `${data.task_id} · ${data.session_id} · 来源：真实本地工具探针`);
  }
  id("story-run").onclick = async () => {
    const button = id("story-run"); button.disabled = true;
    try { const response = await fetch("/api/presentation/stories/" + encodeURIComponent(id("story-select").value), {method: "POST"}); if (!response.ok) throw Error(); showStory(await response.json()); }
    catch { id("story-output").replaceChildren(n("p", "运行未完成；请核对服务与正式ACL依赖，没有生成替代结果。")); }
    finally { button.disabled = false; }
  };
  id("ablation-load").onclick = async () => {
    const root = id("ablation-output"); root.replaceChildren(n("p", "读取归档…"));
    try {
      const response = await fetch("/api/presentation/ablation"); if (!response.ok) throw Error(); const data = await response.json();
      if (data.status !== "available") { root.replaceChildren(n("p", data.message)); return; }
      const fraction = v => !v || !v.denominator ? "N/A" : `${v.count}/${v.denominator}`;
      root.replaceChildren(n("p", `${data.backend === "fixture" ? "离线固定响应｜机制验收，非真实模型收益" : "真实模型｜试跑"} · ${data.manifest.model} · ${data.manifest.commit}`, "source-badge"));
      root.append(table(["组", "首次有效", "最终发布", "修复均值", "有害记忆采用", "跨条件误用", "请求", "耗时(s)", "Token"], Object.entries(data.summary.groups).map(([g, v]) => [g, fraction(v.first_valid), fraction(v.published), v.mean_repair_attempts?.toFixed(2), fraction(v.harmful_reuse), fraction(v.cross_task_misuse), v.requests, v.elapsed_seconds?.toFixed(3), v.total_tokens])));
      root.append(n("p", "最终发布 ≠ 任务完成；工具探针 ≠ Agent端到端成功。"), detail("冻结来源与方法配置", data.manifest), detail("配对统计", data.summary.paired));
      const chooser = n("div", undefined, "presentation-toolbar"), tasks = n("select"), left = n("select"), right = n("select");
      tasks.setAttribute("aria-label", "选择任务及重复编号"); left.setAttribute("aria-label", "左侧方法"); right.setAttribute("aria-label", "右侧方法");
      const pairs = [...new Set(data.rows.map(r => JSON.stringify([r.task_id, r.repeat])))];
      pairs.forEach(p => { const value = JSON.parse(p); const o = n("option", value[0] + " / 重复" + value[1]); o.value = p; tasks.append(o); });
      Object.keys(data.manifest.groups).forEach(g => { left.append(n("option", g)); right.append(n("option", g)); }); right.value = "E5";
      const view = n("div", undefined, "scope-grid");
      function display() { view.replaceChildren(); const [task, repeat] = JSON.parse(tasks.value);
        [left.value, right.value].forEach(group => { const row = data.rows.find(r => r.task_id === task && r.repeat === repeat && r.group === group); const card = panel(group); if (!row) card.append(n("p", "N/A：没有配对轨迹。")); else { const b = n("button", "查看策略与记忆追踪"); b.onclick = () => { tracking({...row, memory_catalog: data.memory_catalog?.[task]}, `${task} / 重复${repeat} / ${group} · ${data.backend}归档`); location.hash = "policy"; }; card.append(b, detail("候选、反馈与轨迹", row)); } view.append(card); }); }
      tasks.onchange = left.onchange = right.onchange = display; chooser.append(n("span", "同任务配对"), tasks, left, right); root.append(chooser, view); display();
    } catch { root.replaceChildren(n("p", "归档加载失败；指标为N/A，可重试。")); }
  };
})();
