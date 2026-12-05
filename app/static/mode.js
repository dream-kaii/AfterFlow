/* 只展示运行模式，不改变原页面、图或业务逻辑。 */
(async function () {
  try {
    const response = await fetch("/healthz");
    if (!response.ok) return;
    const health = await response.json();
    if (health.mode !== "local") return;
    const note = document.createElement("div");
    note.id = "local-mode-notice";
    note.setAttribute("role", "note");
    note.textContent = "本地演示 · 无真实模型 · 业务查询为模拟数据 · SQLite 与本地字词索引（页面中的 MySQL/Milvus 为 live 模式说明）";
    note.style.cssText = "padding:8px 12px;background:#fff6e6;color:#2b2632;border-bottom:2px solid #2b2632;font:13px/1.6 sans-serif;text-align:center;";
    const main = document.querySelector(".main");
    if (main) {
      note.style.flex = "none";
      main.insertBefore(note, main.querySelector("header").nextSibling);
    } else {
      document.body.prepend(note);
    }
    const status = document.querySelector("header .status");
    if (status) status.textContent = "LOCAL DEMO · 无真实模型";
  } catch (error) {
    console.warn("运行模式标识暂时不可用", error);
  }
})();
