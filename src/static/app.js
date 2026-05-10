// ── State ──
let adminKey = localStorage.getItem("admin_key") || "";
let logsPage = 1;
const PAGE_SIZE = 20;

// ── Init ──
document.addEventListener("DOMContentLoaded", () => {
  if (adminKey) {
    showApp();
    loadDashboard();
  } else {
    showLogin();
  }
});

function showLogin() {
  document.getElementById("login-page").style.display = "flex";
  document.getElementById("app").style.display = "none";
}

function showApp() {
  document.getElementById("login-page").style.display = "none";
  document.getElementById("app").style.display = "flex";
}

function login() {
  const key = document.getElementById("admin-key-input").value.trim();
  if (!key) return;
  adminKey = key;
  localStorage.setItem("admin_key", key);
  document.getElementById("login-error").textContent = "";
  showApp();
  loadDashboard();
}

function logout() {
  adminKey = "";
  localStorage.removeItem("admin_key");
  showLogin();
}

// ── API Helper ──
async function api(method, path, body) {
  const opts = {
    method,
    headers: { Authorization: `Bearer ${adminKey}` },
  };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 401) {
    logout();
    throw new Error("认证失败");
  }
  return res.json();
}

// ── Tab Switch ──
function switchTab(name) {
  document.querySelectorAll(".tab-content").forEach((t) => t.classList.remove("active"));
  document.querySelectorAll(".sidebar-nav a").forEach((a) => a.classList.remove("active"));
  document.getElementById(`tab-${name}`).classList.add("active");
  document.querySelector(`[data-tab="${name}"]`).classList.add("active");
  if (name === "channels") loadChannels();
  else if (name === "tokens") loadTokens();
  else if (name === "logs") { logsPage = 1; loadLogs(); }
  else if (name === "dashboard") loadDashboard();
}

// ── Dashboard ──
async function loadDashboard() {
  try {
    const stats = await api("GET", "/admin/stats");
    document.getElementById("stat-channels").textContent = stats.channels || 0;
    document.getElementById("stat-tokens").textContent = stats.tokens || 0;
    document.getElementById("stat-logs").textContent = stats.total_logs || 0;
    document.getElementById("stat-models").textContent = (stats.models || []).length;

    const logsRes = await api("GET", "/admin/logs?page=1&size=10");
    const tbody = document.getElementById("recent-logs");
    if (logsRes.data && logsRes.data.length) {
      tbody.innerHTML = `<table><thead><tr>
        <th>模型</th><th>Token</th><th>金额</th><th>状态</th><th>时间</th>
      </tr></thead><tbody>${
        logsRes.data.map((l) => `<tr>
          <td>${esc(l.model)}</td><td>${l.token_id || "-"}</td>
          <td>${l.amount}</td>
          <td class="${l.success ? "status-active" : "status-inactive"}">${l.success ? "成功" : "失败"}</td>
          <td>${fmtTime(l.created_at)}</td>
        </tr>`).join("")
      }</tbody></table>`;
    } else {
      tbody.innerHTML = '<p class="empty-msg">暂无数据</p>';
    }
  } catch (e) { console.error(e); }
}

// ── Channels ──
async function loadChannels() {
  try {
    const res = await api("GET", "/admin/channels");
    const tbody = document.getElementById("channels-tbody");
    if (!res.data || !res.data.length) {
      tbody.innerHTML = '<tr><td colspan="8"><p class="empty-msg">暂无渠道，点击右上角添加</p></td></tr>';
      return;
    }
    tbody.innerHTML = res.data.map((c) => `<tr>
      <td>${c.id}</td>
      <td>${esc(c.name)}</td>
      <td><span class="status-active">${esc(c.type)}</span></td>
      <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis">${esc(c.base_url)}</td>
      <td>${esc(c.models)}</td>
      <td>${c.weight}</td>
      <td class="${c.status ? "status-active" : "status-inactive"}">${c.status ? "启用" : "禁用"}</td>
      <td>
        <button class="btn-sm btn-edit" onclick="editChannel(${c.id})">编辑</button>
        <button class="btn-sm ${c.status ? "btn-toggle" : "btn-edit"}" onclick="toggleChannel(${c.id},${c.status})">
          ${c.status ? "禁用" : "启用"}
        </button>
        <button class="btn-sm btn-delete" onclick="deleteChannel(${c.id})">删除</button>
      </td>
    </tr>`).join("");
  } catch (e) { console.error(e); }
}

function showChannelForm(data) {
  document.getElementById("ch-id").value = data ? data.id : "";
  document.getElementById("ch-name").value = data ? data.name : "";
  document.getElementById("ch-type").value = data ? data.type : "deepseek";
  document.getElementById("ch-base-url").value = data ? data.base_url : "";
  document.getElementById("ch-api-key").value = "";
  document.getElementById("ch-models").value = data ? data.models : "";
  document.getElementById("ch-weight").value = data ? data.weight : 1;
  document.getElementById("ch-group").value = data ? data.group : "default";
  document.getElementById("channel-form-title").textContent = data ? "编辑渠道" : "添加渠道";
  document.getElementById("channel-modal").style.display = "flex";
}

document.getElementById("channel-form").onsubmit = async (e) => {
  e.preventDefault();
  const id = document.getElementById("ch-id").value;
  const data = {
    name: document.getElementById("ch-name").value,
    type: document.getElementById("ch-type").value,
    base_url: document.getElementById("ch-base-url").value,
    models: document.getElementById("ch-models").value,
    weight: parseInt(document.getElementById("ch-weight").value) || 1,
    group: document.getElementById("ch-group").value || "default",
  };
  const apiKey = document.getElementById("ch-api-key").value;
  if (apiKey) data.api_key = apiKey;

  try {
    if (id) {
      await api("PUT", `/admin/channel/${id}`, data);
    } else {
      await api("POST", "/admin/channel", data);
    }
    closeModal("channel-modal");
    loadChannels();
  } catch (e) { console.error(e); }
};

async function editChannel(id) {
  const res = await api("GET", "/admin/channels");
  const ch = res.data.find((c) => c.id === id);
  if (ch) showChannelForm(ch);
}

async function toggleChannel(id, currentStatus) {
  await api("PUT", `/admin/channel/${id}`, { status: !currentStatus });
  loadChannels();
}

async function deleteChannel(id) {
  if (!confirm("确定删除此渠道？")) return;
  await api("DELETE", `/admin/channel/${id}`);
  loadChannels();
}

// ── Tokens ──
async function loadTokens() {
  try {
    const res = await api("GET", "/admin/tokens");
    const tbody = document.getElementById("tokens-tbody");
    if (!res.data || !res.data.length) {
      tbody.innerHTML = '<tr><td colspan="7"><p class="empty-msg">暂无令牌</p></td></tr>';
      return;
    }
    tbody.innerHTML = res.data.map((t) => `<tr>
      <td>${t.id}</td>
      <td>${esc(t.name)}</td>
      <td style="font-family:monospace;font-size:12px">${esc(t.key)}</td>
      <td>${t.quota || "无限制"}</td>
      <td>${t.used}</td>
      <td class="${t.status ? "status-active" : "status-inactive"}">${t.status ? "启用" : "禁用"}</td>
      <td>
        <button class="btn-sm btn-edit" onclick="editToken(${t.id})">编辑</button>
        <button class="btn-sm ${t.status ? "btn-toggle" : "btn-edit"}" onclick="toggleToken(${t.id},${t.status})">
          ${t.status ? "禁用" : "启用"}
        </button>
        <button class="btn-sm btn-delete" onclick="deleteToken(${t.id})">删除</button>
      </td>
    </tr>`).join("");
  } catch (e) { console.error(e); }
}

function showTokenForm(data) {
  document.getElementById("tk-id").value = data ? data.id : "";
  document.getElementById("tk-name").value = data ? data.name : "";
  document.getElementById("tk-quota").value = data ? data.quota : 0;
  document.getElementById("tk-group").value = data ? data.group : "default";
  document.getElementById("token-form-title").textContent = data ? "编辑令牌" : "添加令牌";
  document.getElementById("token-modal").style.display = "flex";
}

document.getElementById("token-form").onsubmit = async (e) => {
  e.preventDefault();
  const id = document.getElementById("tk-id").value;
  const data = {
    name: document.getElementById("tk-name").value,
    quota: parseFloat(document.getElementById("tk-quota").value) || 0,
    group: document.getElementById("tk-group").value || "default",
  };
  try {
    if (id) {
      await api("PUT", `/admin/token/${id}`, data);
      closeModal("token-modal");
    } else {
      const res = await api("POST", "/admin/token", data);
      closeModal("token-modal");
      if (res.data && res.data.key) {
        document.getElementById("new-key-display").textContent = res.data.key;
        document.getElementById("key-modal").style.display = "flex";
      }
    }
    loadTokens();
  } catch (e) { console.error(e); }
};

async function editToken(id) {
  const res = await api("GET", "/admin/tokens");
  const tk = res.data.find((t) => t.id === id);
  if (tk) showTokenForm(tk);
}

async function toggleToken(id, currentStatus) {
  await api("PUT", `/admin/token/${id}`, { status: !currentStatus });
  loadTokens();
}

async function deleteToken(id) {
  if (!confirm("确定删除此令牌？")) return;
  await api("DELETE", `/admin/token/${id}`);
  loadTokens();
}

function copyKey() {
  const text = document.getElementById("new-key-display").textContent;
  navigator.clipboard.writeText(text).then(() => alert("已复制")).catch(() => alert("复制失败"));
}

// ── Logs ──
async function loadLogs() {
  try {
    const res = await api("GET", `/admin/logs?page=${logsPage}&size=${PAGE_SIZE}`);
    const tbody = document.getElementById("logs-tbody");
    if (!res.data || !res.data.length) {
      tbody.innerHTML = '<tr><td colspan="8"><p class="empty-msg">暂无日志</p></td></tr>';
      return;
    }
    tbody.innerHTML = res.data.map((l) => `<tr>
      <td>${l.id}</td>
      <td>${esc(l.model)}</td>
      <td>${l.prompt_tokens}</td>
      <td>${l.completion_tokens}</td>
      <td>${l.total_tokens}</td>
      <td>${l.amount}</td>
      <td class="${l.success ? "status-active" : "status-inactive"}">${l.success ? "成功" : "失败"}</td>
      <td>${fmtTime(l.created_at)}</td>
    </tr>`).join("");

    const totalPages = Math.ceil((res.total || 0) / PAGE_SIZE);
    const pagination = document.getElementById("logs-pagination");
    let btns = "";
    for (let i = 1; i <= Math.min(totalPages, 10); i++) {
      btns += `<button class="${i === logsPage ? "active" : ""}" onclick="goLogsPage(${i})">${i}</button>`;
    }
    pagination.innerHTML = btns;
  } catch (e) { console.error(e); }
}

function goLogsPage(page) {
  logsPage = page;
  loadLogs();
}

// ── Utils ──
function closeModal(id) { document.getElementById(id).style.display = "none"; }
function esc(s) { if (!s) return "-"; return String(s).replace(/</g,"&lt;").replace(/>/g,"&gt;"); }
function fmtTime(iso) {
  if (!iso) return "-";
  try { return new Date(iso).toLocaleString("zh-CN"); } catch { return iso; }
}
