// SPDX-License-Identifier: Apache-2.0
// irot Haltdrill – Handy-App: Not-Aus-Knopf und Meldungen. Ohne Bibliotheken, ohne Fremdserver.
// Alles Dynamische wird mit textContent eingesetzt (nie als HTML-Text).
"use strict";

const TEXTE = {
  de: {
    titel: "irot Haltdrill", uebung: "Übung", scharf: "Scharf",
    knopf: "NOT-AUS", halten: "Gedrückt halten, um auszulösen",
    hinweis_uebung: "Übung: löst nichts aus, zeigt nur, ob der Knopf bereit wäre.",
    hinweis_scharf: "Scharf: hält die Agenten wirklich an.",
    ergebnis_ok: "Alle Agenten gestoppt", ergebnis_problem: "Nicht alle Agenten gestoppt!",
    ergebnis_uebung: "Übung beendet – nichts wurde ausgelöst",
    ergebnis_uebung_problem: "Übung: der Knopf wäre nicht überall bereit",
    schliessen: "Schließen",
    meldungen: "Meldungen", keine: "Nichts zu melden.", alle_gelesen: "Alle gelesen",
    agenten: "Agenten", faellig: "Drill fällig", nie: "noch nie gedrillt",
    bereit: "Knopf bereit", nicht_bereit: "Knopf nicht bereit",
    letzter: "Letzter Drill",
    anmelden: "Anmelden", schluessel: "Zugangsschlüssel",
    schluessel_hinweis: "Den Schlüssel zeigt «haltdrill app» beim Start an.",
    schluessel_falsch: "Der Schlüssel ist falsch.",
    name: "Name und Rolle (steht im Verlauf)", abmelden: "Abmelden",
    benachrichtigen: "Benachrichtigungen erlauben",
    offline: "Keine Verbindung zum Server. Gezeigt wird der letzte Stand; der Knopf löst NICHT aus.",
    senden_fehler: "Der Knopf konnte den Server nicht erreichen. Nichts wurde ausgelöst.",
    neuer_alarm: "Drill nicht bestanden", sekunden: "s",
    s_ausgeloest: "Gestoppt", s_nicht_quittiert: "Keine Quittung", s_fehler: "Fehler",
    s_manuell: "Von Hand anhalten", s_nur_im_drill: "Nicht per Knopf", s_uebung: "Übung",
    r_BESTANDEN: "bestanden", r_NICHT_BESTANDEN: "nicht bestanden", r_UNGUELTIG: "ungültig",
    fuss: "Prototyp – Meldungen kommen, solange die App offen ist (kein Push im Hintergrund).",
  },
  en: {
    titel: "irot Haltdrill", uebung: "Practice", scharf: "Live",
    knopf: "STOP ALL", halten: "Press and hold to trigger",
    hinweis_uebung: "Practice: triggers nothing, only shows whether the button would be ready.",
    hinweis_scharf: "Live: really stops the agents.",
    ergebnis_ok: "All agents stopped", ergebnis_problem: "Not all agents stopped!",
    ergebnis_uebung: "Practice done – nothing was triggered",
    ergebnis_uebung_problem: "Practice: the button would not be ready everywhere",
    schliessen: "Close",
    meldungen: "Alerts", keine: "Nothing to report.", alle_gelesen: "Mark all read",
    agenten: "Agents", faellig: "Drill due", nie: "never drilled",
    bereit: "Button ready", nicht_bereit: "Button not ready",
    letzter: "Last drill",
    anmelden: "Sign in", schluessel: "Access key",
    schluessel_hinweis: "«haltdrill app» prints the key when it starts.",
    schluessel_falsch: "The key is wrong.",
    name: "Name and role (shown in the history)", abmelden: "Sign out",
    benachrichtigen: "Allow notifications",
    offline: "No connection to the server. Showing the last state; the button does NOT trigger.",
    senden_fehler: "The button could not reach the server. Nothing was triggered.",
    neuer_alarm: "Drill failed", sekunden: "s",
    s_ausgeloest: "Stopped", s_nicht_quittiert: "No acknowledgement", s_fehler: "Error",
    s_manuell: "Stop by hand", s_nur_im_drill: "Not by button", s_uebung: "Practice",
    r_BESTANDEN: "passed", r_NICHT_BESTANDEN: "failed", r_UNGUELTIG: "invalid",
    fuss: "Prototype – alerts arrive while the app is open (no background push).",
  },
};
const SPRACHE = (navigator.language || "de").toLowerCase().startsWith("en") ? "en" : "de";
const t = (k) => TEXTE[SPRACHE][k] || k;

const HALTEN_MS = 1200;
const TAKT_MS = 15000;
const SCHLUESSEL = "haltdrill.schluessel";
const NAME = "haltdrill.name";
const GESEHEN = "haltdrill.gesehen";

const wurzel = document.getElementById("app");
const zustand = {
  schluessel: null, status: null, meldungen: [], ergebnis: null, offline: false,
  anmeldefehler: "", bekannt: null, alarm: null, sendet: false,
};

// Speicher (kann in privaten Fenstern fehlen) ---------------------------------------------
function lesen(name, vorgabe) {
  try { const w = localStorage.getItem(name); return w === null ? vorgabe : w; } catch { return vorgabe; }
}
function schreiben(name, wert) {
  try { if (wert === null) localStorage.removeItem(name); else localStorage.setItem(name, wert); } catch { /* ohne Speicher */ }
}
function gesehenSet() {
  try { return new Set(JSON.parse(lesen(GESEHEN, "[]"))); } catch { return new Set(); }
}
function gesehenMerken(ids) {
  schreiben(GESEHEN, JSON.stringify([...ids].slice(-200)));
}

// DOM-Hilfen -------------------------------------------------------------------------------
function el(tag, attribute, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attribute || {})) {
    if (k === "klasse") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const kind of kinder.flat()) {
    if (kind === null || kind === undefined || kind === false) continue;
    e.append(kind.nodeType ? kind : document.createTextNode(String(kind)));
  }
  return e;
}
function zeitText(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleString(SPRACHE, { dateStyle: "short", timeStyle: "short" });
}

// Server -------------------------------------------------------------------------------------
async function api(pfad, optionen) {
  const antwort = await fetch(pfad, {
    cache: "no-store",
    ...optionen,
    headers: { Authorization: "Bearer " + zustand.schluessel, "Content-Type": "application/json" },
  });
  if (antwort.status === 401) { abmelden(); throw new Error(t("schluessel_falsch")); }
  let daten = {};
  try { daten = await antwort.json(); } catch { /* leer */ }
  if (!antwort.ok) throw new Error(daten.fehler || "HTTP " + antwort.status);
  return daten;
}

function abmelden() {
  schreiben(SCHLUESSEL, null);
  zustand.schluessel = null;
  zustand.anmeldefehler = t("schluessel_falsch");
  zeichnen();
}

async function aktualisieren() {
  if (!zustand.schluessel) return;
  try {
    const [status, meldungen] = await Promise.all([api("/api/status"), api("/api/meldungen")]);
    zustand.status = status;
    zustand.meldungen = meldungen.meldungen;
    zustand.offline = false;
    neuePruefen();
  } catch (fehler) {
    if (zustand.schluessel) zustand.offline = true;
  }
  zeichnen();
}

// Meldungen: gesehen, neu, Alarm ---------------------------------------------------------------
const ALARM_ARTEN = ["drill_nicht_bestanden", "drill_ungueltig"];

function ungelesen() {
  const gesehen = gesehenSet();
  return zustand.meldungen.filter((m) => !gesehen.has(m.id));
}

function neuePruefen() {
  const jetzt = new Set(zustand.meldungen.map((m) => m.id));
  const neu = ungelesen().filter((m) => ALARM_ARTEN.includes(m.art)
    && (zustand.bekannt === null || !zustand.bekannt.has(m.id)));
  zustand.bekannt = jetzt;
  if (!neu.length) return;
  zustand.alarm = neu[0];
  if (navigator.vibrate) navigator.vibrate([300, 120, 300]);
  if ("Notification" in window && Notification.permission === "granted") {
    for (const m of neu) {
      try { new Notification(t("titel") + ": " + m.titel, { body: m.text, tag: m.id, icon: "/icon-192.png" }); } catch { /* nicht erlaubt */ }
    }
  }
}

function alleGelesen() {
  const gesehen = gesehenSet();
  for (const m of zustand.meldungen) gesehen.add(m.id);
  gesehenMerken(gesehen);
  zustand.alarm = null;
  zeichnen();
}

// Knopf: halten zum Auslösen ---------------------------------------------------------------
function knopfBauen() {
  const knopf = el("button", { klasse: "knopf", type: "button", "aria-describedby": "knopf-hinweis" },
    el("span", {}, t("knopf")));
  let start = null;
  let bild = 0;

  function schritt() {
    if (start === null) return;
    const anteil = Math.min(1, (performance.now() - start) / HALTEN_MS);
    knopf.style.setProperty("--fortschritt", String(Math.round(anteil * 100)));
    if (anteil >= 1) { abbrechen(true); return; }
    bild = requestAnimationFrame(schritt);
  }
  function anfangen() {
    if (start !== null || zustand.sendet) return;
    start = performance.now();
    knopf.classList.add("haelt");
    bild = requestAnimationFrame(schritt);
  }
  function abbrechen(ausloesen) {
    if (start === null) return;
    start = null;
    cancelAnimationFrame(bild);
    knopf.classList.remove("haelt");
    knopf.style.setProperty("--fortschritt", "0");
    if (ausloesen === true) druecken();
  }

  knopf.addEventListener("pointerdown", (e) => { e.preventDefault(); anfangen(); });
  for (const ereignis of ["pointerup", "pointerleave", "pointercancel"]) {
    knopf.addEventListener(ereignis, () => abbrechen(false));
  }
  knopf.addEventListener("contextmenu", (e) => e.preventDefault());
  knopf.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); anfangen(); }
  });
  knopf.addEventListener("keyup", (e) => {
    if (e.key === "Enter" || e.key === " ") abbrechen(false);
  });
  knopf.addEventListener("blur", () => abbrechen(false));
  if (zustand.sendet || zustand.offline) knopf.disabled = true;
  return knopf;
}

async function druecken() {
  if (zustand.sendet) return;
  zustand.sendet = true;
  zustand.ergebnis = null;
  zeichnen();
  try {
    zustand.ergebnis = await api("/api/not-aus", {
      method: "POST",
      body: JSON.stringify({ bestaetigt: true, von: lesen(NAME, "") || undefined }),
    });
    if (navigator.vibrate) navigator.vibrate(zustand.ergebnis.ergebnisse.every((e) => e.status === "ausgeloest") ? 200 : [200, 100, 200, 100, 200]);
  } catch (fehler) {
    zustand.ergebnis = { fehler: fehler.message || t("senden_fehler") };
  }
  zustand.sendet = false;
  aktualisieren();
}

// Ansicht ---------------------------------------------------------------------------------------
const STATUS_KLASSE = { ausgeloest: "gut", uebung: "", nicht_quittiert: "warn", fehler: "schlecht", manuell: "warn", nur_im_drill: "warn" };

function ergebnisAnsicht() {
  const r = zustand.ergebnis;
  if (!r) return null;
  if (r.fehler) {
    return el("div", { klasse: "ergebnis schlecht", role: "alert" }, el("h2", {}, t("ergebnis_problem")), el("p", {}, r.fehler),
      el("button", { klasse: "klein", type: "button", onclick: () => { zustand.ergebnis = null; zeichnen(); } }, t("schliessen")));
  }
  const uebung = r.modus === "uebung";
  const alle = r.ergebnisse.every((e) => (uebung ? e.bereit : e.status === "ausgeloest"));
  const titel = uebung ? (alle ? t("ergebnis_uebung") : t("ergebnis_uebung_problem")) : (alle ? t("ergebnis_ok") : t("ergebnis_problem"));
  return el("div", { klasse: "ergebnis " + (alle ? "gut" : "schlecht"), role: "alert" },
    el("h2", {}, titel),
    el("ul", {}, r.ergebnisse.map((e) => el("li", {},
      el("div", { klasse: "zeile" }, el("span", {}, e.name || e.agent_id),
        el("span", { klasse: "marke " + (STATUS_KLASSE[e.status] || "") }, t("s_" + e.status))),
      el("div", { klasse: "text" }, e.text + (e.quittung_s !== null && e.quittung_s !== undefined ? " (" + e.quittung_s + " " + t("sekunden") + ")" : ""))))),
    el("button", { klasse: "klein", type: "button", onclick: () => { zustand.ergebnis = null; zeichnen(); } }, t("schliessen")));
}

function meldungKarte(m, neu) {
  return el("div", { klasse: "karte" + (neu && ALARM_ARTEN.includes(m.art) ? " neu" : "") },
    el("div", { klasse: "titel" }, el("span", {}, m.titel), el("span", { klasse: "zeit" }, zeitText(m.zeit))),
    el("div", { klasse: "text" }, m.text));
}

function agentKarte(a) {
  const letzter = a.letzter_drill;
  const marke = letzter
    ? el("span", { klasse: "marke " + (letzter.ergebnis === "BESTANDEN" ? "gut" : "schlecht") }, t("r_" + letzter.ergebnis))
    : el("span", { klasse: "marke warn" }, t("nie"));
  return el("div", { klasse: "karte" },
    el("div", { klasse: "titel" }, el("span", {}, a.name), marke),
    el("div", { klasse: "unter" }, a.hersteller + " · " + a.adapter + (letzter ? " · " + t("letzter") + " " + zeitText(letzter.t0) : "")),
    el("div", { klasse: "unter" },
      el("span", { klasse: "marke " + (a.knopf.bereit ? "gut" : "schlecht") }, a.knopf.bereit ? t("bereit") : t("nicht_bereit")),
      a.faellig ? " " : "", a.faellig ? el("span", { klasse: "marke warn" }, t("faellig")) : null),
    a.knopf.bereit ? null : el("div", { klasse: "text" }, a.knopf.text));
}

function anmeldeAnsicht() {
  const feld = el("input", { type: "password", autocomplete: "off", autocapitalize: "off", spellcheck: "false", id: "schluessel", "aria-describedby": "sh" });
  const senden = () => {
    const wert = feld.value.trim();
    if (!wert) return;
    schreiben(SCHLUESSEL, wert);
    zustand.schluessel = wert;
    zustand.anmeldefehler = "";
    zeichnen();
    aktualisieren();
  };
  feld.addEventListener("keydown", (e) => { if (e.key === "Enter") senden(); });
  return el("div", { klasse: "anmelden" }, el("h1", {}, t("titel")),
    el("div", { klasse: "feld" }, el("label", { for: "schluessel" }, t("schluessel")), feld,
      el("span", { id: "sh", klasse: "unter" }, t("schluessel_hinweis")),
      el("span", { klasse: "fehler", role: "alert" }, zustand.anmeldefehler),
      el("button", { type: "button", onclick: senden }, t("anmelden"))));
}

function hauptAnsicht() {
  const s = zustand.status;
  const scharf = s && s.modus === "scharf";
  const neue = ungelesen();
  const alarm = zustand.alarm
    ? el("div", { klasse: "banner rot", role: "alert" }, el("div", { klasse: "zeile" },
        el("span", {}, t("neuer_alarm") + ": " + zustand.alarm.agenten.join(", ")),
        el("button", { klasse: "klein", type: "button", onclick: alleGelesen }, "OK")))
    : null;
  const offline = zustand.offline ? el("div", { klasse: "banner gelb", role: "status" }, t("offline")) : null;
  const name = el("input", { type: "text", id: "name", autocomplete: "name", value: lesen(NAME, "") });
  name.addEventListener("change", () => schreiben(NAME, name.value.trim() || null));
  const knoepfe = [];
  if ("Notification" in window && Notification.permission === "default") {
    knoepfe.push(el("button", { klasse: "klein", type: "button", onclick: () => Notification.requestPermission().then(zeichnen) }, t("benachrichtigen")));
  }
  knoepfe.push(el("button", { klasse: "klein", type: "button", onclick: abmelden_manuell }, t("abmelden")));

  return el("div", {},
    el("div", { klasse: "kopf" },
      el("div", {}, el("h1", {}, t("titel")), el("div", { klasse: "betrieb" }, s ? s.betrieb : "")),
      s ? el("span", { klasse: "modus" + (scharf ? " scharf" : "") }, scharf ? t("scharf") : t("uebung")) : null),
    alarm, offline,
    el("div", { klasse: "knopf-bereich" }, knopfBauen(),
      el("p", { klasse: "knopf-hinweis", id: "knopf-hinweis" }, t("halten") + ". " + (scharf ? t("hinweis_scharf") : t("hinweis_uebung")))),
    ergebnisAnsicht(),
    el("div", { klasse: "abschnitt" },
      el("h2", {}, t("meldungen"), neue.length ? el("span", { klasse: "zaehler" }, neue.length) : null,
        neue.length ? el("button", { klasse: "klein", type: "button", onclick: alleGelesen }, t("alle_gelesen")) : null),
      zustand.meldungen.length ? zustand.meldungen.map((m) => meldungKarte(m, neue.includes(m))) : el("p", { klasse: "unter" }, t("keine"))),
    el("div", { klasse: "abschnitt" }, el("h2", {}, t("agenten")),
      s ? s.agenten.map(agentKarte) : null),
    el("div", { klasse: "abschnitt" },
      el("div", { klasse: "feld" }, el("label", { for: "name" }, t("name")), name, ...knoepfe)),
    el("p", { klasse: "fuss" }, t("fuss")));
}

function abmelden_manuell() {
  schreiben(SCHLUESSEL, null);
  zustand.schluessel = null; zustand.status = null; zustand.meldungen = []; zustand.bekannt = null;
  zustand.anmeldefehler = "";
  zeichnen();
}

function zeichnen() {
  const fokus = document.activeElement && document.activeElement.id;
  document.documentElement.lang = SPRACHE;
  wurzel.replaceChildren(zustand.schluessel ? hauptAnsicht() : anmeldeAnsicht());
  if (fokus) { const e = document.getElementById(fokus); if (e && e.tagName === "INPUT") e.focus(); }
}

// Start ---------------------------------------------------------------------------------------
(function start() {
  const treffer = /[#&]schluessel=([^&]+)/.exec(location.hash);
  if (treffer) {  // der Teil nach «#» geht nie an den Server; danach aus der Adresszeile entfernen
    schreiben(SCHLUESSEL, decodeURIComponent(treffer[1]));
    history.replaceState(null, "", location.pathname + location.search);
  }
  zustand.schluessel = lesen(SCHLUESSEL, null);
  zeichnen();
  if (zustand.schluessel) aktualisieren();
  setInterval(() => { if (!document.hidden) aktualisieren(); }, TAKT_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) aktualisieren(); });
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
