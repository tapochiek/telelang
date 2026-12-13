"use strict";
const $ = id => document.getElementById(id);
const key = location.hash.slice(1) || sessionStorage.getItem("session");
if (key) sessionStorage.setItem("session", key);
history.replaceState(null, "", "/");

const dark = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
document.documentElement.classList.toggle("dark", dark === "dark");
$("theme").onclick = () => {
  const active = document.documentElement.classList.toggle("dark");
  localStorage.setItem("theme", active ? "dark" : "light");
};

function item(tag, text, css = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = css;
  return node;
}
function error(msg) {
  $("error").hidden = !msg;
  $("error").textContent = msg;
}
async function request(action, data = {}) {
  try {
    const response = await fetch("/api/" + action, {
      method: "POST",
      headers: {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
      body: JSON.stringify(data)
    });
    if (response.status === 403) throw Error("Откройте ссылку текущего сеанса из терминала.");
    if (!response.ok) throw Error("Запрос отклонён. Проверьте проект и параметры запроса.");
    return await response.json();
  } catch (e) {
    error(e instanceof TypeError ? "Нет связи с локальным сервером." : e.message);
    $("status").textContent = "Недоступен";
  }
}

let revision, lastLog, pending = false;
async function refresh(action = "state") {
  const state = await request(action);
  if (!state) return;
  if (state.revision !== revision) {
    revision = state.revision;
    error(state.error);
    $("project").textContent = state.project + " / " + state.entry;
    $("bot").textContent = state.bot || "TeleLang";
    $("info").replaceChildren();
    for (const [name, value] of [["Точка входа", state.entry], ["Модулей", state.modules.length], ["Команд", state.commands.length]]) {
      $("info").append(item("dt", name), item("dd", value));
    }
    $("modules").replaceChildren(...state.modules.map(m => item("li", m)));
    $("buttons").replaceChildren();
    $("commands").replaceChildren(...state.commands.map(cmd => {
      const button = item("button", cmd);
      button.onclick = () => send(cmd, $("mode").value === "reply" ? "reply" : "message");
      return button;
    }));
    for (const input of $("send").elements) input.disabled = Boolean(state.error);
  }
  $("status").textContent = state.error ? "Ошибка" : "Локально";
  const signature = JSON.stringify(state.logs);
  if (lastLog === signature) return;
  lastLog = signature;
  const log = $("log");
  const bottom = log.scrollHeight - log.scrollTop - log.clientHeight < 30;
  log.replaceChildren(...state.logs.map(([time, level, msg]) => {
    const line = item("div", "");
    line.append(item("time", time), item("b", level, level === "Ошибка" ? "bad" : ""), item("span", msg));
    return line;
  }));
  if (bottom) log.scrollTop = log.scrollHeight;
}

function bubble(text, mine = false) {
  $("welcome").hidden = true;
  const history = $("history");
  history.append(item("div", text, mine ? "bubble mine" : "bubble"));
  history.scrollTop = history.scrollHeight;
}
async function send(text, mode, index) {
  if (pending || !text.trim()) return;
  pending = true;
  try {
    const data = await request("send", {text, mode, index});
    if (!data) return;
    error("");
    const d = data.debug;
    const rows = entries => entries.map(x => x.name + " · " + x.type + " = " + JSON.stringify(x.value));
    $("trace").textContent = [
      d.steps + " инструкций · " + d.ms + " мс",
      ...d.errors.map(e => e.file + ":" + e.line + " " + e.type + " — " + e.message),
      "Переменные", ...rows(d.variables), "Результаты функций", ...rows(d.returns)
    ].join("\\n");
    bubble(text, true);
    data.messages.forEach(msg => bubble(msg));
    $("buttons").replaceChildren(...data.buttons.map(({label, webapp}, i) => {
      const button = item("button", label);
      button.onclick = () => {
        if (webapp) {
          $("mode").value = "webapp";
          $("mode").onchange();
          $("text").focus();
        }
        send(label, "button", i);
      };
      return button;
    }));
    $("history").scrollTop = $("history").scrollHeight;
    await refresh();
  } finally {
    pending = false;
  }
}
$("mode").onchange = () => {
  $("text").placeholder = $("mode").value === "webapp" ? "Данные Mini App…" : "Сообщение или команда…";
};
$("send").onsubmit = e => {
  e.preventDefault();
  if (pending) return;
  send($("text").value, $("mode").value);
  $("text").value = "";
};
$("reload").onclick = () => refresh("reload");
$("clear").onclick = () => {
  $("history").replaceChildren($("welcome"));
  $("welcome").hidden = false;
  $("buttons").replaceChildren();
};
$("copy").onclick = async () => {
  await navigator.clipboard.writeText($("log").innerText);
  $("copy").textContent = "Скопировано";
  setTimeout(() => $("copy").textContent = "Копировать", 1200);
};

let page = 1;
async function database(n = 1) {
  const data = await request("database", {table:$("table").value, column:$("column").value, q:$("query").value, page:n});
  if (!data) return;
  $("noData").hidden = Boolean(data.tables.length);
  $("records").hidden = !data.tables.length;
  if (!data.tables.length) return;
  page = data.page;
  const column = $("column").value;
  $("table").replaceChildren(...data.tables.map(t => new Option(t, t, false, t === data.table)));
  $("column").replaceChildren(new Option("Все столбцы", ""), ...data.columns.map(c => new Option(c.name, c.name, false, c.name === column)));
  $("schema").replaceChildren(...data.columns.map(c => item("li", c.name + " · " + c.type + (c.pk ? " · PK" : "") + (c.required ? " · NOT NULL" : ""))));
  const header = document.createElement("tr");
  header.append(...data.columns.map(c => item("th", c.name)));
  $("fields").replaceChildren(header);
  $("rows").replaceChildren(...data.rows.map(row => {
    const tr = document.createElement("tr");
    tr.append(...row.map(value => item("td", value ?? "NULL")));
    return tr;
  }));
  $("total").textContent = "Записей: " + data.total + " · Стр. " + page + " из " + Math.max(1, Math.ceil(data.total / data.size));
  $("prev").disabled = page <= 1;
  $("next").disabled = page * data.size >= data.total;
}
$("filters").onsubmit = e => { e.preventDefault(); database(); };
$("table").onchange = () => {
  $("column").value = $("query").value = "";
  database();
};
$("prev").onclick = () => database(page - 1);
$("next").onclick = () => database(page + 1);
function tab(db) {
  $("chatTab").setAttribute("aria-pressed", !db);
  $("dbTab").setAttribute("aria-pressed", db);
  $("studio").hidden = db;
  $("database").hidden = !db;
  if (db) database();
}
$("chatTab").onclick = () => tab(false);
$("dbTab").onclick = () => tab(true);

async function poll() {
  if (!document.hidden) await refresh();
  setTimeout(poll, 1000);
}
poll();
