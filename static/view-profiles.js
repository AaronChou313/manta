/* Profiles & Tools views */
(() => {
  const M = window.MihomoWeb;
  const { state, esc, fmtBytes, fmtAgo, api, toast, openModal, closeModal, render, refreshCurrent } = M;

  function openProfileModal(existing = null) {
    openModal(`
      <h2 style="font-size:18px;margin-bottom:16px">${existing ? "编辑配置" : "导入订阅 / 配置"}</h2>
      <div class="form-field"><label>名称</label><input id="pfName" value="${esc(existing?.name || "")}" placeholder="例如：My subscription" /></div>
      <div class="form-field"><label>订阅地址（可选）</label><input type="password" autocomplete="off" id="pfUrl" value="${esc(existing?.url || "")}" placeholder="https://example.org/profile.yaml" /></div>
      <div class="form-field"><label>age X25519 私钥 · 可选</label><input id="pfAge" type="password" autocomplete="off" placeholder="${existing?.encrypted ? "已保存，留空保留" : "仅用于 age 订阅，保存在本机"}"></div>
      <button class="pill-btn" id="visualEdit">可视化编辑 · 节点 / 代理组 / 规则</button>
      <section id="visualPanel" hidden></section>
      <div class="form-field"><label>完整 YAML · 更新订阅会替换原文</label><textarea id="pfText" rows="10" spellcheck="false" placeholder="粘贴标准 Clash / Mihomo YAML…"></textarea></div>
      <div class="form-field"><label>优先规则 · 每行一条，订阅更新后保留</label>
        <textarea id="pfRules" rows="3" placeholder="DOMAIN,example.org,DIRECT"></textarea></div>
      <div id="pfSchedule" class="form-field">
        <label><input id="pfAuto" type="checkbox" style="width:auto" ${existing?.interval ? "checked" : ""}> 自动更新</label>
        <label for="pfMinutes">间隔（分钟）</label>
        <input id="pfMinutes" type="number" min="1" max="43200" required value="${Math.round(existing?.interval * 60) || 360}">
      </div>
      ${existing?.history?.length ? `<details><summary>历史版本 · 恢复后暂停自动更新</summary>
        <div class="profile-actions">${existing.history.map(t => `<button class="pill-btn" data-stamp="${Number(t)}">恢复 ${new Date(t*1000).toLocaleString()}</button>`).join("")}</div></details>` : ""}
      <div style="display:flex;justify-content:flex-end;gap:8px">
        <button class="pill-btn" id="pfCancel">取消</button>
        <button class="pill-btn primary" id="pfSave">保存</button>
      </div>
    `);
    document.getElementById("visualEdit").onclick = () => window.MantaTools.editor().catch(e=>toast(e.message,true));
    const urlField = document.getElementById("pfUrl");
    const auto = document.getElementById("pfAuto");
    const minutes = document.getElementById("pfMinutes");
    function syncSchedule() {
      document.getElementById("pfSchedule").hidden = !urlField.value.trim();
      minutes.disabled = !auto.checked || !urlField.value.trim();
    }
    urlField.oninput = auto.onchange = syncSchedule;
    syncSchedule();
    document.getElementById("pfText").value = existing?.source || "";
    document.getElementById("pfRules").value = (existing?.overrides || []).join("\n");
    window.MantaTools.templates(document.getElementById("pfRules"));
    document.querySelectorAll("[data-stamp]").forEach(b => b.onclick = async () => {
      if (!confirm("恢复配置原文及优先规则？订阅地址不变。")) return;
      b.disabled = true;
      try {
        await api("/profiles/" + encodeURIComponent(existing.id) + "/restore/" + b.dataset.stamp, {method:"POST"});
        state.profiles = await api("/profiles");
        closeModal();
        render();
        toast("已恢复，自动更新已暂停");
      } catch(e) { toast(e.message,true); }
      finally { b.disabled = false; }
    });
    document.getElementById("pfCancel").onclick = closeModal;
    document.getElementById("pfSave").onclick = async () => {
      const body = {
        age_key: document.getElementById("pfAge").value.trim() || null,
        name: document.getElementById("pfName").value.trim(),
        url: document.getElementById("pfUrl").value.trim(),
        text: document.getElementById("pfText").value || null,
        interval: minutes.disabled ? 0 : Number(minutes.value) / 60,
        overrides: document.getElementById("pfRules").value.split("\n").map(r => r.trim()).filter(Boolean),
      };
      if (!document.getElementById("visualPanel").hidden) return toast("请先写回 YAML，或关闭可视化编辑",true);
      if (!minutes.reportValidity()) return;
      if (existing && (body.url !== existing.url || body.age_key) && body.url) {
        if (body.text !== existing.source) return toast("请分开修改订阅地址和 YAML", true);
        body.text = null;
      }
      const save = document.getElementById("pfSave");
      save.disabled = true;
      try {
        toast("正在校验并保存配置…");
        if (existing) {
          await api(`/profiles/${encodeURIComponent(existing.id)}`, { method: "PUT", body });
        } else {
          await api("/profiles", { method: "POST", body });
        }
        state.profiles = await api("/profiles");
        closeModal();
        render();
        toast("配置已保存");
      } catch (e) { toast(e.message, true); }
      finally { save.disabled = false; }
    };
  }

  function addProfile() {
    openModal(`<h2>添加配置</h2><div class="pf-import">
      <button data-type="link">链接<small>订阅 URL</small></button>
      <button data-type="file">文件<small>YAML / YML</small></button>
      <button data-type="camera">摄像头<small>扫描订阅二维码</small></button>
      <button data-type="qr">二维码<small>本地识别图片</small></button>
      <button data-type="text">自定义<small>粘贴或编写 YAML</small></button>
    </div><button class="pill-btn" id="cancelAdd">取消</button>`);
    document.getElementById("cancelAdd").onclick = closeModal;
    document.querySelectorAll(".pf-import button").forEach(b => b.onclick = () => {
      const type = b.dataset.type;
      if (type === "camera") return window.MantaTools.camera(u=>{
        openProfileModal();
        const field=document.getElementById("pfUrl");field.value=u.href;field.oninput();
        document.getElementById("pfName").value=u.hostname;
      }).catch(e=>toast(e.message,true));
      if (type === "text" || type === "link") {
        openProfileModal();
        document.getElementById(type === "text" ? "pfText" : "pfUrl").focus();
        return;
      }
      const input = document.createElement("input");
      input.type = "file";
      input.accept = type === "qr" ? "image/*" : ".yaml,.yml,.txt";
      input.onchange = async () => {
        const file = input.files[0];
        if (!file) return;
        try {
          if (file.size > (type === "qr" ? 12000000 : 3000000)) throw Error("文件过大");
          if (type === "file") {
            const text = await file.text();
            openProfileModal();
            document.getElementById("pfText").value = text;
            document.getElementById("pfName").value = file.name.replace(/\.[^.]+$/, "");
          } else {
            const img = await createImageBitmap(file);
            const c = document.createElement("canvas");
            const scale = Math.min(1, 2000 / Math.max(img.width,img.height));
            c.width = img.width * scale;
            c.height = img.height * scale;
            const ctx = c.getContext("2d");
            ctx.drawImage(img,0,0,c.width,c.height);
            img.close();
            const result = window.jsQR(ctx.getImageData(0,0,c.width,c.height).data,c.width,c.height);
            if (!result) throw Error("未识别到二维码");
            const url = new URL(result.data.trim());
            if (!["https:", "http:"].includes(url.protocol)) throw Error("请使用订阅链接二维码");
            openProfileModal();
            document.getElementById("pfUrl").value = url.href;
            document.getElementById("pfUrl").oninput();
            document.getElementById("pfName").value = url.hostname;
          }
        } catch(e) { toast(e.message, true); }
      };
      input.click();
    });
  }

  function renderProfiles(root, data = state.profiles) {
    if (!data) {
      root.innerHTML = `<div class="page-header"><h1 class="page-title">配置</h1></div><div class="card">正在加载配置列表…</div>`;
      return;
    }
    if (data.external) {
      const m = data.managed;
      root.innerHTML = `<h3 style="margin:24px 0 12px">系统订阅管理</h3>
        ${m ? `<section class="card profile-card active">
          <strong>${esc(m.host || "本地配置")}</strong>
          <div class="card-sub">${m.count} 条代理记录 · ${m.rules.length} 条规则 · 文件更新于 ${new Date(m.updated * 1000).toLocaleString()}</div>
          <div class="profile-actions">
            ${m.refresh ? '<button class="pill-btn primary" data-op="refresh">更新订阅</button>' : ""}
            ${m.priority ? '<button class="pill-btn" data-op="priority">优先规则</button>' : ""}
            <button class="pill-btn" data-op="rules">编辑规则</button>
            ${m.backup ? '<button class="pill-btn" data-op="restore">恢复上一版</button>' : ""}
          </div></section>` : '<p class="card-sub">只读接管 · 订阅由原服务管理</p>'}
        ${data.providers.length ? "<h3>内核提供方</h3>" + data.providers.map(p => esc(p.name) + " · " + p.count).join(" / ") : ""}`;
      async function apply(action, button, text = "") {
        button.disabled = true;
        const label = button.textContent;
        button.textContent = "处理中…";
        try {
          const result = await api("/attached", {method:"POST", timeout:180000,
            body:{action, version:m.version, text}});
          if (action === "rules" || action === "priority") closeModal();
          state.profiles = await api("/profiles");
          render();
          toast(result.changed ? "已更新并加载配置" : "配置没有变化");
        } catch (e) { toast(e.message, true); }
        finally { button.disabled = false; button.textContent = label; }
      }
      root.querySelectorAll("[data-op]").forEach(button => button.onclick = () => {
        const action = button.dataset.op;
        if (action === "rules" || action === "priority") {
          openModal(`<h2>${action === "priority" ? "优先规则" : "分流规则"}</h2><p class="card-sub">${action === "priority" ? "每行一条 YAML 列表项，更新订阅后保留。清空可移除。" : "按顺序匹配。订阅更新可能覆盖本次修改。"}</p>
            <div class="form-field"><textarea aria-label="规则 YAML" id="rulesYaml" rows="14" spellcheck="false"></textarea></div>
            <div class="profile-actions"><button class="pill-btn" id="cancelRules">取消</button>
            <button class="pill-btn primary" id="saveRules">校验并应用</button></div>`);
          const editor = document.getElementById("rulesYaml");
          editor.value = m[action].map(r => "- " + JSON.stringify(r)).join("\n");
          document.getElementById("cancelRules").onclick = closeModal;
          document.getElementById("saveRules").onclick = e => apply(action, e.target, editor.value.trim() || "[]");
        } else if (action !== "restore" || confirm("恢复上一版完整配置并重新加载？")) {
          apply(action, button);
        }
      });
      return;
    }
    const items = [...(data.items || [])];
    const sort = localStorage.getItem("manta-sort") || "updated";
    if (sort === "name") items.sort((a,b) => a.name.localeCompare(b.name,"zh"));
    if (sort === "size") items.sort((a,b) => b.size - a.size);
    if (data.system) items.unshift({id:"system",name:data.system,active:!data.active,system:true});
    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">配置</h1>
        <div class="header-actions">
          <button class="icon-btn" id="btnRefreshAll" title="同步全部订阅">↻</button>
          <select class="pf-sort" aria-label="排序"><option value="updated">最近更新</option><option value="name">名称</option><option value="size">大小</option></select>
          <button class="icon-btn primary" style="background:var(--accent);color:white" id="btnAddProfile" title="添加配置">＋</button>
        </div>
      </div>
      <div class="profile-actions" style="margin-bottom:16px">
        <button class="pill-btn" id="pfGlobal">全局覆写 · ${data.global_rules?.length||0}</button>
        <button class="pill-btn" id="pfArchive">备份与 WebDAV</button>
      </div>
      <div class="profile-grid">
      ${items.map(p => {
        const u = p.usage || {};
        const used = (u.upload || 0) + (u.download || 0);
        const sub = p.system ? "系统订阅" : p.remote ? "远程" : "本地";
        return `<section class="card profile-card pf-row ${p.active ? "active" : ""}" data-activate="${p.id}" tabindex="0">
          <div class="pf-line"><strong>${esc(p.name)}</strong>
            <small>${p.active ? "✓ 使用中" : p.updated ? fmtAgo(p.updated) : "切回"}</small>
            ${p.system ? "" : `<button class="icon-btn" aria-label="配置操作" data-more>•••</button>`}
          </div>
          <div class="card-sub">${sub} · ${p.system ? (data.managed ? data.managed.count + " 条代理记录" : "保留原配置") : fmtBytes(p.size) + " · " + p.counts.proxies + " 节点 · " + p.counts.rules + " 规则"}</div>
          ${p.remote ? `<div class="card-sub">${p.failed ? "同步失败 · " : ""}${p.interval ? "每 " + Math.round(p.interval * 60) + " 分钟" : "手动更新"} · ${fmtAgo(p.updated)}</div>` : ""}
          ${u.total ? `<progress max="${Number(u.total)}" value="${Number(used)}"></progress><small>${fmtBytes(used)} / ${fmtBytes(u.total)}</small>` : ""}
          ${u.expire ? `<small>到期 ${new Date(u.expire*1000).toLocaleDateString()}</small>` : ""}
          ${p.system ? "" : `<div popover class="pf-menu">
            <button data-act="edit" data-id="${p.id}">编辑</button>
            <button data-act="extend" data-id="${p.id}">扩展规则</button>
            ${p.remote ? `<button data-act="refresh" data-id="${p.id}">同步并预览</button>` : ""}
            ${!p.active ? `<button data-act="compare" data-id="${p.id}">对比规则</button>` : ""}
            <button data-act="copy" data-id="${p.id}">复制为本地配置</button>
            <a href="/api/profiles/${p.id}/download" download>导出 YAML</a>
            ${p.active ? "" : `<button class="danger" data-act="del" data-id="${p.id}">删除</button>`}
          </div>`}
        </section>`;
      }).join("") || '<p class="card-sub">还没有配置，点击右上角 ＋ 导入。</p>'}</div>
      <div id="systemPanel"></div>`;
    if (data.managed) renderProfiles(root.querySelector("#systemPanel"), {external:true,managed:data.managed,providers:[]});
    document.getElementById("pfGlobal").onclick=window.MantaTools.globalRules;
    document.getElementById("pfArchive").onclick=window.MantaTools.backup;
    const selector = root.querySelector(".pf-sort");
    selector.value = sort;
    selector.onchange = () => { localStorage.setItem("manta-sort", selector.value); render(); };
    root.querySelectorAll("[data-more]").forEach(btn => {
      const card = btn.closest("section"), menu = card.querySelector(".pf-menu");
      btn.onclick = () => {
        const r = btn.getBoundingClientRect();
        menu.showPopover();
        menu.style.left = Math.max(8, r.right - menu.offsetWidth) + "px";
        menu.style.top = Math.max(8, Math.min(innerHeight - menu.offsetHeight - 8,r.bottom)) + "px";
      };
      card.oncontextmenu = e => { e.preventDefault(); btn.click(); };
    });
    document.getElementById("btnAddProfile").onclick = addProfile;
    document.getElementById("btnRefreshAll").onclick = async () => {
      toast("正在批量刷新远程订阅…");
      try {
        if (data.managed?.refresh) await api("/attached", {method:"POST", timeout:180000, body:{action:"refresh",version:data.managed.version}});
        const batch = await api("/profiles/refresh-all", { method: "POST" });
        state.profiles = await api("/profiles");
        render();
        const failed = batch.results.filter(r => !r.ok).length; toast(failed ? `有 ${failed} 个订阅刷新失败` : "全部远程订阅已刷新", !!failed);
      } catch (e) { toast(e.message, true); }
    };

    document.querySelectorAll("[data-activate]").forEach(card => {
      card.onkeydown = e => { if (e.target === card && e.key === "Enter") card.click(); };
      card.onclick = async e => {
        if (e.target.closest("button,a")) return;
        const id = card.dataset.activate;
        if (items.find(x => x.id === id)?.active) return;
        toast("正在切换配置…");
        try {
          await api(`/profiles/${encodeURIComponent(id)}/activate`, { method: "POST" });
          state.profiles = await api("/profiles");
          state.overview = null;
          state.proxies = null;
          render();
          toast("配置已切换并生效");
        } catch (err) { toast(err.message, true); }
      };
    });

    document.querySelectorAll("[data-act]").forEach(btn => {
      btn.onclick = async e => {
        e.stopPropagation();
        btn.closest(".pf-menu").hidePopover();
        const { act, id } = btn.dataset;
        const prof = items.find(x => x.id === id);
        try {
          if (act === "compare") {
            const d = await api("/profiles/" + encodeURIComponent(id) + "/compare");
            openModal(`<h2>分流规则 · ${d.before} → ${d.after}</h2>
              <p class="card-sub">仅比较配置规则，不含额外保留的系统直连规则。</p>
              <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(d.diff.join("\n") || "规则相同")}</pre>
              ${d.truncated ? "仅显示前 300 行" : ""}
              <button class="pill-btn" id="diffClose">关闭</button>`);
            document.getElementById("diffClose").onclick = closeModal;
          } else if (act === "refresh") {
            await window.MantaTools.preview(id);
          } else if (["edit","extend","copy"].includes(act)) {
            const full = await api(`/profiles/${encodeURIComponent(id)}`);
            if (act === "copy") {
              openProfileModal();
              document.getElementById("pfName").value = full.name + " 副本";
              document.getElementById("pfText").value = full.source;
              document.getElementById("pfRules").value = full.overrides.join("\n");
            } else {
              openProfileModal(full);
              if (act === "extend") document.getElementById("pfRules").focus();
            }

          } else if (act === "del") {
            if (!confirm("删除配置及其历史版本？")) return;
            await api(`/profiles/${encodeURIComponent(id)}`, { method: "DELETE" });
            state.profiles = await api("/profiles");
            render();
            toast("已删除配置");
          }
        } catch (err) { toast(err.message, true); }
      };
    });
  }

  function renderTools(root) {
    const q = (state.ruleSearch || "").trim().toLowerCase();
    const rules = (state.rules || []).filter(r =>
      !q || (r.payload || "").toLowerCase().includes(q) || (r.proxy || "").toLowerCase().includes(q) || (r.type || "").toLowerCase().includes(q)
    );

    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">工具</h1>
        <div class="header-actions">
          <button class="pill-btn" id="btnRestartKernel">重启内核</button>
          <button class="pill-btn danger" id="btnFlushConn">清理全部连接</button>
        </div>
      </div>

      <div class="group-tabs">
        <button class="pill-btn ${state.toolTab === "rules" ? "active" : ""}" data-tt="rules">分流规则 (${(state.rules || []).length})</button>
        <button class="pill-btn ${state.toolTab === "logs" ? "active" : ""}" data-tt="logs">实时日志 (${(state.logs || []).length})</button>
      </div>

      ${state.toolTab === "rules" ? `
        <section class="card">
          <div class="card-head">
            <span class="card-label">当前生效规则</span>
            <input class="search-input" id="ruleSearch" placeholder="搜索域名 / 策略…" value="${esc(state.ruleSearch)}" />
          </div>
          <div style="overflow-x:auto;max-height:calc(100vh - 280px);overflow-y:auto">
            <table class="data-table">
              <thead><tr><th>#</th><th>类型</th><th>匹配内容</th><th>目标策略</th><th>命中</th></tr></thead>
              <tbody>
                ${rules.map((r, i) => `
                  <tr>
                    <td class="card-sub">${r.index ?? i}</td>
                    <td><span class="mini-tag">${esc(r.type)}</span></td>
                    <td style="font-family:var(--mono)">${esc(r.payload || "—")}</td>
                    <td><strong>${esc(r.proxy)}</strong></td>
                    <td class="card-sub">${r.extra?.hitCount ?? 0}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </section>
      ` : `
        <section class="card">
          <div class="card-head"><span class="card-label">Mihomo 运行日志（最新 250 条）</span></div>
          <div class="log-box">
            ${(state.logs || []).slice().reverse().map(l => `
              <div><span style="color:${l.type === "error" ? "var(--bad)" : l.type === "warning" ? "var(--warn)" : "var(--accent)"}">${esc(l.type)}</span> ${esc(l.payload)}</div>
            `).join("") || '<span class="card-sub">等待新日志…</span>'}
          </div>
        </section>
      `}
    `;

    document.querySelectorAll("[data-tt]").forEach(btn => {
      btn.onclick = () => { state.toolTab = btn.dataset.tt; refreshCurrent(true); };
    });
    const rs = document.getElementById("ruleSearch");
    if (rs) rs.oninput = e => { state.ruleSearch = e.target.value; render(); };

    document.getElementById("btnRestartKernel").hidden = !!state.overview?.external;
    document.getElementById("btnRestartKernel").onclick = async () => {
      toast("正在重启 Mihomo 内核…");
      try {
        await api("/engine/restart", { method: "POST" });
        state.overview = null;
        toast("内核重启完成");
      } catch (e) { toast(e.message, true); }
    };
    document.getElementById("btnFlushConn").onclick = async () => {
      try {
        await api("/connections", { method: "DELETE" });
        toast("已清理全部连接");
      } catch (e) { toast(e.message, true); }
    };
  }

  M.registerView("profiles", renderProfiles);
  M.registerView("tools", renderTools);
})();
