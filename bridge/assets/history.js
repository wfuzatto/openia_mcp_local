"use strict";
async function refreshHistory() {
  try {
    const data = await request("/ui/history");
    const list = el("history");
    list.replaceChildren();
    for (const job of data.jobs) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = (labels[job.status] || job.status) + " - " + new Date(job.created * 1000).toLocaleString("pt-BR") + " - " + job.id;
      button.addEventListener("click", () => watch(job.id));
      item.append(button);
      list.append(item);
    }
    if (!data.jobs.length) list.textContent = "Nenhum pedido registrado.";
  } catch (err) { setStatus(err.message); }
}
document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("refresh").addEventListener("click", refreshHistory);
});
