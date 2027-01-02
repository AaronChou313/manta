(() => {
  const {api,esc,toast,openModal,closeModal,state,render} = window.MihomoWeb;
  const $ = id => document.getElementById(id);
  const call = (action,body) => api("/profiles-tools/"+action,{method:"POST",body});
  const rows = text => text.split("\n").map(s=>s.trim()).filter(Boolean);
  async function done(message) {
    state.profiles=await api("/profiles");
    closeModal(); render(); toast(message);
  }
  function click(id,fn) {
    const b=$(id);
    b.onclick=async()=>{ b.disabled=true; try { await fn(); } catch(e){toast(e.message,true);} finally {b.disabled=false;} };
  }

  function backup(){
    openModal(`<h2>加密备份与恢复</h2><p class="card-sub">包含订阅地址、age 密钥和历史记录。恢复只合并新配置，暂停其自动更新，不切换当前配置。</p>
      <div class="form-field"><label>备份口令 · 至少 10 个字符</label><input type="password" id="archiveKey" autocomplete="new-password"></div>
      <div class="profile-actions"><button class="pill-btn primary" id="downloadBackup">下载备份</button><button class="pill-btn" id="loadBackup">恢复文件</button></div>
      <details><summary>WebDAV · 手动同步</summary>
      <div class="form-field"><input id="davURL" placeholder="https://host/path/manta.age"><input id="davUser" placeholder="用户名"><input type="password" id="davToken" placeholder="应用密码" autocomplete="off"></div>
      <div class="profile-actions"><button id="davPush" class="pill-btn">上传备份</button><button id="davPull" class="pill-btn">下载合并</button></div></details>
      <button class="pill-btn" id="endBackup">关闭</button>`);
    const args=()=>({password:$("archiveKey").value});
    click("endBackup",closeModal);
    click("downloadBackup",async()=>{
      const data=await call("backup",args());
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(data.file),c=>c.charCodeAt(0))]));
      a.download="manta-"+new Date().toISOString().slice(0,10)+".age"; a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    });
    click("loadBackup",()=>{
      const f=document.createElement("input"); f.type="file";f.accept=".age";
      f.onchange=async()=>{
        try {
          const file=f.files[0]; if(!file || file.size>64000000) throw Error("文件过大");
          const reader=new FileReader();
          const raw=await new Promise((ok,no)=>{reader.onload=()=>ok(reader.result.split(",")[1]);reader.onerror=no;reader.readAsDataURL(file);});
          const r=await call("restore",{...args(),file:raw});await done("合并了 "+r.count+" 份配置");
        }catch(e){toast(e.message,true);}
      };f.click();
    });
    for (const op of ["Push","Pull"]) click("dav"+op,async()=>{
      if(op==="Push" && !confirm("覆盖指定 WebDAV 文件？")) return;
      const r=await call(op.toLowerCase(),{...args(),url:$("davURL").value.trim(),user:$("davUser").value,token:$("davToken").value});
      await done(op==="Push"?"已上传加密备份":"合并了 "+r.count+" 份配置");
    });
  }

  function templates(text){
    const bar=document.createElement("div");
    bar.className="profile-actions";
    bar.innerHTML='<select class="pf-sort" aria-label="规则模板"></select><button class="pill-btn">追加</button><button class="pill-btn">存为模板</button><button class="pill-btn">删除模板</button>';
    text.after(bar);
    const [select,load,save,del]=bar.children;
    const show=()=>select.replaceChildren(new Option("规则模板",""),...Object.keys(state.profiles.sets||{}).map(n=>new Option(n,n)));
    show();
    load.onclick=()=>{if(select.value)text.value=rows(text.value).concat(state.profiles.sets[select.value]).join("\n");};
    async function update(name,rules){
      try{
        state.profiles.sets=(await call("sets",{name,rules})).sets;
        show(); toast("模板库已更新");
      }catch(e){toast(e.message,true);}
    }
    save.onclick=()=>{
      const name=prompt("模板名称")?.trim();
      if(name && (!Object.hasOwn(state.profiles.sets||{},name)||confirm("覆盖同名模板？"))) update(name,rows(text.value));
    };
    del.onclick=()=>{if(select.value&&confirm("删除模板？已追加的规则不受影响。"))update(select.value,null);};
  }

  function globalRules(){
    openModal(`<h2>全局优先规则</h2><p class="card-sub">每行一条，在配置库的单独规则之前匹配。系统配置保持原样。</p>
    <div class="form-field"><textarea id="globalText" rows="10"></textarea></div>
    <div class="profile-actions"><button class="pill-btn" id="globalCancel">取消</button><button class="pill-btn primary" id="globalSave">校验并应用</button></div>`);
    $("globalText").value=(state.profiles.global_rules||[]).join("\n");
    templates($("globalText"));
    click("globalCancel",closeModal);
    click("globalSave",async()=>{
      if(state.profiles.active && !confirm("将重新加载使用中的配置，可能中断连接。继续吗？"))return;
      await call("global",{rules:rows($("globalText").value)});await done("全局规则已保存");
    });
  }

  async function preview(id){
    toast("正在下载并校验…");
    const d=await call("preview",{id});
    openModal(`<h2>更新预览</h2><p class="card-sub">可能包含节点凭据，请勿分享。五分钟内有效。</p>
      <pre class="changes">${d.lines.map(l=>`<span class="${l.startsWith("+")?"add":l.startsWith("-")?"remove":""}">${esc(l)}</span>`).join("\n")||"配置原文没有变化"}</pre>
      ${d.more?"仅显示前 300 行":""}<div class="profile-actions"><button class="pill-btn" id="previewCancel">取消</button>
      <button class="pill-btn primary" id="previewApply">应用本次下载</button></div>`);
    click("previewCancel",closeModal);
    click("previewApply",async()=>{await call("accept",{id});await done("已应用更新");});
  }

  async function camera(onURL){
    if(!navigator.mediaDevices?.getUserMedia) throw Error("摄像头需要 HTTPS 或本机访问，请改用图片");
    const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:"environment"}});
    openModal('<video id="qrVideo" style="width:100%" autoplay muted playsinline></video><button class="pill-btn" id="qrStop">取消扫码</button>');
    const v=$("qrVideo"), canvas=document.createElement("canvas");v.srcObject=stream;
    const stop=()=>{clearInterval(timer);stream.getTracks().forEach(t=>t.stop());};
    const timer=setInterval(()=>{
      if(!v.isConnected || !v.getClientRects().length){stop();return;}
      if(!v.videoWidth)return;
      canvas.width=v.videoWidth;canvas.height=v.videoHeight;
      const ctx=canvas.getContext("2d",{willReadFrequently:true});ctx.drawImage(v,0,0);
      const qr=window.jsQR(ctx.getImageData(0,0,canvas.width,canvas.height).data,canvas.width,canvas.height);
      if(qr){stop();closeModal();try{const u=new URL(qr.data.trim());if(!/^https?:$/.test(u.protocol))throw Error();onURL(u);}catch{toast("请扫描 HTTP(S) 订阅链接",true);}}
    },250);
    click("qrStop",()=>{stop();closeModal();});
  }

  async function editor(){
    const source=$("pfText"), root=$("visualPanel");
    if(!root.hidden){root.hidden=true;return;}
    const {doc}=await call("parse",{text:source.value});
    root.hidden=false;
    root.innerHTML=`<div class="profile-actions"><button class="pill-btn" data-tabkey="proxies">节点</button>
    <button class="pill-btn" data-tabkey="proxy-groups">代理组</button><button class="pill-btn" data-tabkey="rules">分流规则</button></div>
    <div id="visualRows"></div><div class="profile-actions"><button class="pill-btn" id="visualAdd">＋ 新增</button>
    <button class="pill-btn primary" id="visualWrite">写回 YAML</button></div>
    <p class="card-sub">写回将重新排版并移除注释，最后点击保存生效。更新订阅会覆盖原文。</p>`;
    let tab="proxies";
    function draw(){
      const list=doc[tab] ||= [];
      const names=["DIRECT","REJECT",...(doc.proxies||[]).map(n=>n.name),...(doc["proxy-groups"]||[]).map(n=>n.name)];
      const host=$("visualRows");host.replaceChildren(); const options=new Map();
      list.forEach((row,i)=>{
        const box=document.createElement("details"), title=document.createElement("summary");
        title.textContent=(i+1)+" · "+(tab==="rules"?row:row.name||"新条目");box.append(title);
        host.append(box);
        function field(label,value,set,opts=[],type="text"){
          const wrap=document.createElement("label");wrap.textContent=label;
          const el=document.createElement("input");el.type=type;el.value=value??"";
          if(opts.length){
            const key=opts.join("\n");
            if(options.has(key))el.setAttribute("list",options.get(key));else{
            const dl=document.createElement("datalist");dl.id="opts-"+i+"-"+box.childElementCount;
            for(const opt of opts){const o=document.createElement("option");o.value=opt;dl.append(o);}
            el.setAttribute("list",dl.id);host.append(dl);options.set(key,dl.id);}
          }
          el.onchange=()=>set(el.value);wrap.append(el);box.append(wrap);
        }
        if(tab==="rules"){
          const parts=row.split(",");
          const end=parts.at(-1)==="no-resolve"?parts.length-2:parts.length-1;
          let kind=parts[0],value=parts.slice(1,end).join(","),dest=parts[end];
          const sync=()=>{list[i]=[kind,...(kind==="MATCH"?[]:[value]),dest,...parts.slice(end+1)].join(",");title.textContent=list[i];};
          field("类型",kind,x=>{kind=x;sync();},["DOMAIN","DOMAIN-SUFFIX","DOMAIN-KEYWORD","IP-CIDR","PROCESS-NAME","GEOIP","MATCH"]);
          field("匹配值",value,x=>{value=x;sync();});field("策略",dest,x=>{dest=x;sync();},names);
        }else{
          const prop=(label,k,opts=[],type="text")=>field(label,row[k],v=>{
            if(v)row[k]=type==="number"?Number(v):v;else delete row[k];
            if(k==="name")title.textContent=v;
          },opts,type);
          prop("名称","name");
          if(tab==="proxies"){
            prop("协议","type",["ss","vmess","vless","trojan","socks5","http","hysteria2","tuic"]);
            prop("服务器","server");prop("端口","port",[],"number");prop("用户名","username");prop("密码","password",[],"password");
            prop("UUID","uuid");prop("加密算法","cipher");prop("前置代理 · 链式连接","dialer-proxy",names);
          }else{
            prop("类型","type",["select","url-test","fallback","load-balance"]);
            field("组成员 · 按顺序用逗号分隔",(row.proxies||[]).join(","),v=>row.proxies=v.split(",").map(x=>x.trim()).filter(Boolean));
            prop("测速 URL","url");prop("间隔（秒）","interval",[],"number");
          }
        }
        for(const [label,offset] of [["↑", -1],["↓",1],["删除",0]]){
          const b=document.createElement("button");b.className="pill-btn";b.textContent=label;
          b.disabled=i+offset<0||i+offset>=list.length;
          b.onclick=()=>{const [item]=list.splice(i,1);if(offset)list.splice(i+offset,0,item);draw();};box.append(b);
        }
      });
    }
    root.querySelectorAll("[data-tabkey]").forEach(b=>b.onclick=()=>{tab=b.dataset.tabkey;draw();});
    click("visualAdd",()=>{doc[tab].push(tab==="rules"?"DOMAIN,example.org,DIRECT":tab==="proxies"?{type:"socks5"}:{type:"select",proxies:["DIRECT"]});draw();const last=$("visualRows").querySelector("details:last-of-type");last.open=true;last.scrollIntoView();});
    click("visualWrite",async()=>{source.value=(await call("yaml",{doc})).text;root.hidden=true;});
    draw();
  }
  window.MantaTools={templates,backup,globalRules,preview,camera,editor};
})();
