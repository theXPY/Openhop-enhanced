// Seeds the LOCAL wrangler dev (127.0.0.1:8799) with a few Explorar items for testing inside OpenCode.
const B = "http://127.0.0.1:8799";
const UA = { "User-Agent": "openhop/4.0.0", "Content-Type": "application/json" };
const post = async (p, body, token) => {
  const r = await fetch(B + p, { method: "POST", headers: { ...UA, ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) });
  return [r.status, await r.json().catch(() => ({}))];
};
const [s1, j] = await post("/api/rank/join", { handle: "pruebas" });
console.log("join", s1, j.handle);
const tok = j.token;
const items = [
  { kind: "skill", title: "Revisar código en español", summary: "Revisa tus cambios y explica los fallos en español sencillo.",
    text: "# Revisar\n\nLee el diff y explica cada problema en español sencillo, con el arreglo propuesto.", tags: ["review", "es"], lang: "es" },
  { kind: "command", title: "Escribir tests", summary: "Crea pruebas para el archivo abierto.",
    text: "Escribe pruebas para $ARGUMENTS. Usa el framework que ya tenga el proyecto.", tags: ["tests"], lang: "es" },
  { kind: "rules", title: "Respuestas cortas", summary: "Pide al modelo respuestas breves y sin relleno.",
    text: "- Responde corto.\n- Nada de introducciones.\n- Si no sabes algo, dilo.", tags: ["estilo"], lang: "es" },
  { kind: "prompt", title: "Explícame este proyecto", summary: "Un resumen del proyecto para empezar.",
    text: "Lee el proyecto y explícame en 10 líneas qué hace, cómo se ejecuta y dónde está lo importante.", tags: ["inicio"], lang: "es" },
];
for (const it of items) {
  const [s, r] = await post("/api/explore/submit", it, tok);
  console.log("submit", it.kind, s, r.ok ? r.id || "" : r.code || JSON.stringify(r));
}
