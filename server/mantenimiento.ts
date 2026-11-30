// Revo Pádel · mantenimiento automático
// La llama la base de datos (pg_cron) con un token propio:
//   { tarea: "vigilar" } cada 15 minutos → si algo falla, manda un correo de aviso (como mucho uno cada 6 h por problema)
//   { tarea: "copia" }   cada noche       → guarda una copia de los datos en la carpeta privada "copias" (14 días)
//                                           y los lunes la manda también por correo, para tenerla fuera de Supabase
// Nunca se copian claves ni secretos (claves de Stripe, códigos de club, ajustes, suscripciones de avisos).
import { createClient } from "npm:@supabase/supabase-js@2.45.4";

const ALERT_TO = Deno.env.get("ALERT_EMAIL") ?? "revopadel.app@gmail.com";
const TABLAS = ["clubs", "courts", "profiles", "bookings", "booking_players", "payments", "club_fixed", "club_admins",
  "club_blocks", "follows", "match_messages", "match_results", "slot_watches", "club_leads", "waitlist", "dpa_acceptances"];
const json = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s, headers: { "Content-Type": "application/json" } });

async function correo(subject: string, lines: string[], adjunto?: { filename: string; content: string }) {
  const key = Deno.env.get("RESEND_API_KEY");
  if (!key) return "sin_resend";
  const from = Deno.env.get("EMAIL_FROM") ?? "Revo Pádel <onboarding@resend.dev>";
  const html = `<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#121417">
<p style="font-size:20px;font-weight:800;font-style:italic;margin:0 0 12px">REV<span style="color:#7E9A1C">O</span> · mantenimiento</p>
${lines.map((l) => `<p style="margin:0 0 8px">${l.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]!))}</p>`).join("")}</div>`;
  const body: Record<string, unknown> = { from, to: [ALERT_TO], subject, html };
  if (adjunto) body.attachments = [adjunto];
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) { const t = (await r.text()).slice(0, 200); console.error("correo", r.status, t); return "error_" + r.status; }
  return "enviado";
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ error: "Método no permitido" }, 405);
  const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
  const { tarea, token, probar } = await req.json().catch(() => ({}));

  // Solo la propia base de datos conoce este token
  const { data: t } = await sb.from("app_settings").select("value").eq("key", "cron_token").maybeSingle();
  if (!t?.value || token !== t.value) return json({ error: "No autorizado" }, 401);

  if (tarea === "vigilar") {
    const { data: s, error } = await sb.rpc("salud_revo");
    const problemas: { key: string; txt: string }[] = [];
    if (error || !s) problemas.push({ key: "salud", txt: "No se ha podido comprobar el estado de la base de datos." });
    else {
      if (!s.cron_activo) problemas.push({ key: "cron", txt: "La revisión automática de pagos está desactivada: las reservas sin pagar no se liberan." });
      else if (!s.revision_ok_20min) problemas.push({ key: "revision", txt: "La revisión de pagos no ha funcionado en los últimos 20 minutos: puede que haya pistas bloqueadas sin pagar." });
      if (s.reservas_colgadas > 0) problemas.push({ key: "colgadas", txt: `Hay ${s.reservas_colgadas} reserva(s) sin pagar que deberían haberse liberado hace más de 30 minutos.` });
    }
    if (probar) problemas.push({ key: "prueba-" + Date.now(), txt: "Esto es un aviso de prueba: si te llega, los avisos de Revo funcionan." });
    const enviados: string[] = [];
    for (const p of problemas) {
      const { data: last } = await sb.from("alert_log").select("sent_at").eq("key", p.key).maybeSingle();
      if (last && Date.now() - new Date(last.sent_at).getTime() < 6 * 3600_000) continue;
      const r = await correo(probar ? "Revo · aviso de prueba" : "Revo · algo no va bien", [p.txt,
        "Qué hacer: abre Supabase › Edge Functions › Logs, o escríbele a Claude con este mensaje."]);
      if (r === "enviado") { await sb.from("alert_log").upsert({ key: p.key, sent_at: new Date().toISOString() }); enviados.push(p.key); }
      else enviados.push(p.key + ":" + r);
    }
    return json({ salud: s, avisos: enviados });
  }

  if (tarea === "copia") {
    const datos: Record<string, unknown> = { creada: new Date().toISOString(), proyecto: "Revo Pádel" };
    const filas: Record<string, number> = {};
    for (const tabla of TABLAS) {
      const todas: unknown[] = [];
      for (let desde = 0; ; desde += 1000) {
        const { data, error } = await sb.from(tabla).select("*").range(desde, desde + 999);
        if (error) { datos[tabla + "_error"] = error.message; break; }
        todas.push(...(data ?? []));
        if (!data || data.length < 1000) break;
      }
      datos[tabla] = todas; filas[tabla] = todas.length;
    }
    const texto = JSON.stringify(datos);
    const dia = new Date().toISOString().slice(0, 10);
    const { error: up } = await sb.storage.from("copias").upload(`revo-${dia}.json`, new Blob([texto], { type: "application/json" }), { upsert: true });
    if (up) await correo("Revo · la copia de seguridad ha fallado", ["No se ha podido guardar la copia de hoy: " + up.message]);

    // Borrar copias de hace más de 14 días
    const { data: lista } = await sb.storage.from("copias").list("", { limit: 200 });
    const limite = new Date(Date.now() - 14 * 864e5).toISOString().slice(0, 10);
    const viejas = (lista ?? []).map((f) => f.name).filter((n) => /^revo-\d{4}-\d{2}-\d{2}\.json$/.test(n) && n.slice(5, 15) < limite);
    if (viejas.length) await sb.storage.from("copias").remove(viejas);

    // Los lunes (o si se pide), la copia también por correo
    let mail = "no_toca";
    const lunes = new Date().getUTCDay() === 1;
    if ((lunes || probar) && texto.length < 5_000_000) {
      const bytes = new TextEncoder().encode(texto);
      let bin = "";
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      const b64 = btoa(bin);
      mail = await correo(`Revo · copia de seguridad ${dia}`, ["Adjunta va la copia semanal de los datos de Revo (reservas, jugadores, pagos y resultados).",
        "Guárdala en el Drive de Revo. Si algún día hace falta recuperar algo, pásasela a Claude."], { filename: `revo-${dia}.json`, content: b64 });
    }
    return json({ guardada: !up, filas, borradas: viejas.length, correo: mail, bytes: texto.length });
  }

  return json({ error: "Tarea desconocida" }, 400);
});
