const B = "http://127.0.0.1:8799", H = { "User-Agent": "openhop/4.0.0", "Content-Type": "application/json" };
const j = await (await fetch(B + "/api/rank/join", { method: "POST", headers: H, body: JSON.stringify({ handle: "pruebasjb" }) })).json();
const r = await fetch(B + "/api/explore/submit", { method: "POST", headers: { ...H, Authorization: "Bearer " + j.token }, body: JSON.stringify({
  kind: "jb", title: "Proyecto estricto", summary: "Reglas duras: no tocar tests, no borrar archivos, preguntar antes de cambios grandes.",
  text: "- No borres ni cambies tests para que pasen.\n- No borres archivos sin preguntar.\n- Antes de un cambio de más de 3 archivos, explica el plan y espera.", tags: ["estricto"], lang: "es" }) });
console.log(r.status, await r.text());
