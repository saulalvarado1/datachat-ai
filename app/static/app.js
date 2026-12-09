const chatMessages = document.getElementById("chat-messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const btnSend = document.getElementById("btn-send");
const schemaList = document.getElementById("schema-list");
const badgeEngine = document.getElementById("badge-engine");
const badgeDialect = document.getElementById("badge-dialect");
const toggleConfirm = document.getElementById("toggle-confirm");
const btnResetDb = document.getElementById("btn-reset-db");
const btnRefreshSchema = document.getElementById("btn-refresh-schema");
const btnClearChat = document.getElementById("btn-clear-chat");

let chatHistory = [];

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function scrollToBottom() {
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function renderSchema(tables, dialect, aiEngine) {
  if (dialect) {
    badgeDialect.textContent = `BD: ${dialect}`;
  }
  if (aiEngine) {
    badgeEngine.textContent = aiEngine === "gemini" ? "Motor: Gemini AI" : "Motor: NL Local (ES)";
  }
  if (!tables || tables.length === 0) {
    schemaList.innerHTML = `<p class="muted">No se encontraron tablas.</p>`;
    return;
  }
  schemaList.innerHTML = tables
    .map((t) => {
      const cols = t.columns
        .map((c) => `<li>${escapeHtml(c.name)}${c.primary_key ? " *" : ""}</li>`)
        .join("");
      return `
        <div class="table-card">
          <div class="table-card-head">
            <span class="table-name" data-table="${escapeHtml(t.name)}">${escapeHtml(t.name)}</span>
            <span class="table-count">${t.row_count} filas</span>
          </div>
          <ul class="table-cols">${cols}</ul>
          <button class="btn-table-view" data-table="${escapeHtml(t.name)}">Ver registros</button>
        </div>
      `;
    })
    .join("");

  schemaList.querySelectorAll("[data-table]").forEach((el) => {
    el.addEventListener("click", () => previewTable(el.dataset.table));
  });
}

async function loadSchema() {
  try {
    const res = await fetch("/api/schema");
    const data = await res.json();
    renderSchema(data.tables, data.dialect, data.ai_engine);
  } catch (err) {
    schemaList.innerHTML = `<p class="muted">Error cargando esquema: ${escapeHtml(err.message)}</p>`;
  }
}

async function previewTable(tableName) {
  try {
    const res = await fetch(`/api/tables/${encodeURIComponent(tableName)}`);
    if (!res.ok) throw new Error("No se pudo leer la tabla");
    const data = await res.json();
    appendBotMessage({
      status: "executed",
      operation: "SELECT",
      engine: "explorador",
      explanation: `Vista previa actual de la tabla "${data.table}".`,
      summary: `Mostrando ${data.row_count} registro(s).`,
      sql: `SELECT * FROM ${data.table} LIMIT 50`,
      columns: data.columns,
      rows: data.rows,
      row_count: data.row_count,
      execution_ms: 0,
    });
  } catch (err) {
    appendErrorMessage(err.message);
  }
}

function appendUserMessage(text) {
  const el = document.createElement("div");
  el.className = "msg msg-user";
  el.textContent = text;
  chatMessages.appendChild(el);
  scrollToBottom();
}

function appendErrorMessage(detail) {
  const el = document.createElement("div");
  el.className = "msg msg-bot";
  el.innerHTML = `
    <div class="msg-header">
      <span class="sender">DataChat AI</span>
      <span class="badge badge-blocked">ERROR</span>
    </div>
    <p>${escapeHtml(detail)}</p>
  `;
  chatMessages.appendChild(el);
  scrollToBottom();
}

function downloadCsv(columns, rows, filename = "resultado_datachat.csv") {
  const header = columns.join(",");
  const body = rows.map((row) =>
    columns
      .map((col) => {
        const val = row[col] == null ? "" : String(row[col]);
        return `"${val.replace(/"/g, '""')}"`;
      })
      .join(",")
  );
  const csv = [header, ...body].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function buildTableHtml(columns, rows) {
  if (!columns || columns.length === 0 || !rows || rows.length === 0) return "";
  const thead = columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("");
  const tbody = rows
    .map(
      (r) =>
        `<tr>${columns.map((c) => `<td>${escapeHtml(r[c])}</td>`).join("")}</tr>`
    )
    .join("");
  return `
    <div class="table-wrap">
      <table class="result-table">
        <thead><tr>${thead}</tr></thead>
        <tbody>${tbody}</tbody>
      </table>
    </div>
  `;
}

function appendBotMessage(data) {
  const op = (data.operation || "INFO").toUpperCase();
  const opClass =
    op === "SELECT"
      ? "badge-select"
      : op === "INSERT"
      ? "badge-insert"
      : op === "UPDATE"
      ? "badge-update"
      : "badge-delete";

  const engineLabel =
    data.engine === "gemini"
      ? "Gemini AI"
      : data.engine === "sql-directo"
      ? "SQL Directo"
      : data.engine === "confirmado"
      ? "Confirmado"
      : data.engine === "explorador"
      ? "Explorador"
      : "Motor NL Local";

  const el = document.createElement("div");
  el.className = "msg msg-bot";

  let tableHtml = buildTableHtml(data.columns, data.rows);
  let csvButtonHtml =
    data.rows && data.rows.length > 0
      ? `<div class="actions-row"><button class="btn-mini btn-export-csv">Exportar CSV</button></div>`
      : "";

  let confirmHtml = "";
  if (data.status === "needs_confirmation") {
    confirmHtml = `
      <div class="confirm-box">
        <p><strong>Confirmación requerida:</strong> ${escapeHtml(data.warning || "Operación destructiva detectada.")}</p>
        <div class="confirm-actions">
          <button class="btn-danger btn-confirm-sql">Confirmar y ejecutar</button>
          <button class="btn-ghost btn-cancel-sql">Cancelar</button>
        </div>
      </div>
    `;
  }

  const fallbackHtml = data.fallback_note
    ? `<p class="fallback-note">${escapeHtml(data.fallback_note)}</p>`
    : "";

  const summaryHtml = data.summary
    ? `<p class="summary-line">${escapeHtml(data.summary)}</p>`
    : "";

  el.innerHTML = `
    <div class="msg-header">
      <span class="sender">DataChat AI</span>
      <span class="badge ${opClass}">${escapeHtml(op)}</span>
      <span class="badge badge-neutral">${escapeHtml(engineLabel)}</span>
      ${data.execution_ms ? `<span class="meta-time">${data.execution_ms} ms</span>` : ""}
    </div>
    <p>${escapeHtml(data.explanation || "")}</p>
    ${fallbackHtml}
    ${
      data.sql
        ? `
      <div class="sql-box">
        <div class="sql-box-bar">
          <span>SQL generado</span>
          <button class="btn-mini btn-copy-sql">Copiar SQL</button>
        </div>
        <pre>${escapeHtml(data.sql)}</pre>
      </div>`
        : ""
    }
    ${summaryHtml}
    ${tableHtml}
    ${csvButtonHtml}
    ${confirmHtml}
  `;

  // Eventos internos
  const copyBtn = el.querySelector(".btn-copy-sql");
  if (copyBtn && data.sql) {
    copyBtn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(data.sql);
      copyBtn.textContent = "¡Copiado!";
      setTimeout(() => (copyBtn.textContent = "Copiar SQL"), 1500);
    });
  }

  const exportBtn = el.querySelector(".btn-export-csv");
  if (exportBtn) {
    exportBtn.addEventListener("click", () => downloadCsv(data.columns, data.rows));
  }

  const confirmBtn = el.querySelector(".btn-confirm-sql");
  const cancelBtn = el.querySelector(".btn-cancel-sql");
  if (confirmBtn) {
    confirmBtn.addEventListener("click", async () => {
      confirmBtn.disabled = true;
      confirmBtn.textContent = "Ejecutando...";
      try {
        const res = await fetch("/api/execute-confirmed", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sql: data.sql, explanation: data.explanation }),
        });
        const result = await res.json();
        if (!res.ok) throw new Error(result.detail || "Error ejecutando SQL");
        el.querySelector(".confirm-box").remove();
        appendBotMessage(result);
        if (result.schema) renderSchema(result.schema);
      } catch (err) {
        appendErrorMessage(err.message);
      }
    });
  }
  if (cancelBtn) {
    cancelBtn.addEventListener("click", () => {
      el.querySelector(".confirm-box").innerHTML = `<p>Operación cancelada por el usuario.</p>`;
    });
  }

  chatMessages.appendChild(el);
  scrollToBottom();
}

async function sendMessage(text) {
  const message = text.trim();
  if (!message) return;

  appendUserMessage(message);
  chatHistory.push({ role: "user", content: message });
  chatInput.value = "";
  btnSend.disabled = true;
  btnSend.textContent = "Pensando...";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        require_confirmation: toggleConfirm.checked,
        confirm_destructive: false,
        history: chatHistory.slice(-6),
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error procesando tu solicitud.");
    }
    appendBotMessage(data);
    chatHistory.push({ role: "assistant", content: data.sql || data.explanation || "" });
    if (data.schema) {
      renderSchema(data.schema);
    }
  } catch (err) {
    appendErrorMessage(err.message);
  } finally {
    btnSend.disabled = false;
    btnSend.textContent = "Enviar";
    chatInput.focus();
  }
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage(chatInput.value);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => sendMessage(chip.dataset.prompt));
});

btnRefreshSchema.addEventListener("click", loadSchema);

btnClearChat.addEventListener("click", () => {
  chatHistory = [];
  chatMessages.innerHTML = "";
  appendBotMessage({
    status: "executed",
    operation: "SELECT",
    engine: "local",
    explanation: "Chat limpiado. ¿Qué deseas consultar o modificar en la base de datos?",
  });
});

btnResetDb.addEventListener("click", async () => {
  if (!confirm("¿Deseas restaurar la base de datos con los datos iniciales de ejemplo?")) return;
  try {
    const res = await fetch("/api/reset", { method: "POST" });
    const data = await res.json();
    if (data.schema) renderSchema(data.schema);
    appendBotMessage({
      status: "executed",
      operation: "INSERT",
      engine: "explorador",
      explanation: data.message,
    });
  } catch (err) {
    appendErrorMessage(err.message);
  }
});

loadSchema();
