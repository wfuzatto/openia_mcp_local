"use strict";
const el = id => document.getElementById(id);
let csrf = "", generation = 0, pending = null;
const labels = {queued:"Na fila", running:"Processando", done:"Concluído", failed:"Falhou"};
async function request(path, options = {}) {
  const res = await fetch(path, {...options, headers:{"X-CSRF-Token":csrf, ...options.headers}, cache:"no-store"});
  if (!res.ok) throw new Error("Erro HTTP " + res.status);
  return res.json();
}
function setStatus(text) { el("status").textContent = text; }
async function watch(id) {
  const current = ++generation;
  el("jobid").value = id;
  el("result").hidden = true;
  try {
    while (current === generation) {
      const job = await request("/ui/jobs/" + encodeURIComponent(id));
      setStatus((labels[job.status] || job.status) + " · " + id);
      if (job.status === "done" || job.status === "failed") {
        el("result").textContent = job.result || job.error || "Sem resposta.";
        el("result").hidden = false;
        refreshHistory();
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
  } catch (err) { if (current === generation) setStatus(err.message + ". Consulte o ID novamente."); }
}
el("message").addEventListener("input", () => {
  el("count").textContent = el("message").value.length + " / 12000";
});
el("form").addEventListener("submit", async event => {
  event.preventDefault();
  const message = el("message").value.trim();
  if (!message) return;
  // Reutiliza a chave quando a resposta do POST se perde.
  if (!pending || pending.message !== message) pending = {message, key:crypto.randomUUID()};
  el("send").disabled = true;
  try {
    const job = await request("/ui/jobs", {method:"POST", headers:{"Content-Type":"application/json","Idempotency-Key":pending.key}, body:JSON.stringify({message})});
    pending = null;
    watch(job.id);
  } catch (err) { setStatus(err.message + ". Você pode tentar novamente."); }
  finally { el("send").disabled = false; }
});
el("lookup").addEventListener("click", () => {
  const id = el("jobid").value.trim();
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) watch(id);
  else setStatus("Informe um UUID válido.");
});
request("/ui/session").then(session => {
  csrf = session.csrf;
  el("mode").textContent = session.mode === "automatic" ? "Modo automático" : "Modo Work assistido";
  el("send").disabled = false;
  refreshHistory();
}).catch(() => { el("mode").textContent = "Falha na conexão. Recarregue a página."; });
