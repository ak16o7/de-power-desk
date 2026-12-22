/* DE Power Desk v5 — front end. No build step, Plotly bundled locally. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const REFRESH_S = Math.max(60, parseInt(document.body.dataset.refresh, 10) || 300);

  // ---------- language ----------
  // <html lang> is set in <head> before first paint (stored choice, else the
  // browser language). Static text exists in both languages in the page
  // (data-lang, CSS shows one); generated text comes from TXT via tr().
  const LANG_KEY = 'dpd-lang';
  const lang = () => (document.documentElement.lang === 'en' ? 'en' : 'de');
  const LOCALE = () => (lang() === 'en' ? 'en-GB' : 'de-DE');
  let NF0, NF2;
  function setNumberFormats() {
    NF0 = new Intl.NumberFormat(LOCALE(), { maximumFractionDigits: 0 });
    NF2 = new Intl.NumberFormat(LOCALE(), { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  }
  setNumberFormats();
  const TXT = {
    // status bar, header
    loading: ['lädt…', 'loading…'], asOf: ['Stand {t}', 'As of {t}'], errorIn: ['Fehler: {p}', 'Error: {p}'],
    incompleteIn: ['{p} unvollständig', '{p} incomplete'],
    incompleteInfo: ['Mindestens eine Quelle ist unvollständig; Details stehen im jeweiligen Panel.', 'At least one source is incomplete; see the panel for details.'],
    allComplete: ['Alle Quellen vollständig', 'All sources complete'], liveNext: ['Live: Neues erscheint sofort', 'Live: new data appears at once'],
    nextUpdate: ['Nächstes Update in {s} s', 'Next update in {s} s'], liveOff: ['Live aus', 'Live off'],
    themeLight: ['Helles Design', 'Light theme'], themeDark: ['Dunkles Design', 'Dark theme'], ntpActive: ['netztransparenz.de aktiv', 'netztransparenz.de active'],
    // v5.11: ENTSO-E did not answer for one part; its last values stay
    keptAt: ['{p} Stand {t}', '{p} as of {t}'], keptMissing: ['{p} fehlt', '{p} missing'],
    keptInfo: ['ENTSO-E antwortet dafür gerade nicht. Der letzte Stand bleibt stehen, die Abfrage läuft weiter.', 'ENTSO-E is not answering for this right now. The last values stay, and the desk keeps asking.'],
    noData: ['Keine Daten für diese Auswahl veröffentlicht.', 'No data published for this selection.'], toggleKey: ['ein-/ausblenden', 'show / hide'],
    // v5.9: stale official actuals and the control-area bridge
    staleIn: ['Ist-Daten veraltet: {p}', 'Actuals stale: {p}'],
    staleInfo: ['Die offiziellen Ist-Werte von ENTSO-E sind älter als {n} Minuten.', 'The official ENTSO-E actuals are older than {n} minutes.'],
    lagSince: ['{a} fehlt bei ENTSO-E seit {t}', '{a} missing on ENTSO-E since {t}'], lagNone: ['{a} fehlt bei ENTSO-E', '{a} missing on ENTSO-E'],
    thenEst: ['danach geschätzt', 'estimated from then on'], thenStale: ['Werte danach fehlen', 'no values after that'],
    lagInfo: ['ENTSO-E veröffentlicht die Deutschland-Summe erst, wenn alle vier Regelzonen geliefert haben. Vorläufige Werte: Summe der übrigen Regelzonen plus Schätzung der fehlenden; Details unter „Quellen & Methodik“.',
      'ENTSO-E publishes the German total only once all four control areas have delivered. Preliminary values: sum of the other control areas plus an estimate of the missing one; see “Sources & methodology”.'],
    bordersLag: ['Grenzen ohne aktuelle Flüsse: {b}', 'Borders without current flows: {b}'],
    estOf: ['{a} geschätzt', '{a} estimated'], areaSum: ['Summe der Regelzonen', 'control-area sum'],
    actualPrelim: ['Ist vorläufig', 'Actual preliminary'], officialTo: ['offiziell bis {t}', 'official through {t}'],
    loadActPrelim: ['Last Ist vorläufig', 'Load actual preliminary'], residActPrelim: ['Residuallast Ist vorläufig', 'Residual load actual preliminary'],
    minAgo: ['· {n} min alt', '· {n} min ago'], minAgoTitle: ['Minuten seit Ende dieser Viertelstunde', 'Minutes since the end of this quarter-hour'],
    // signal tiles
    avg1h: ['Ø 1 h', '1 h avg'], avgDay: ['Ø Tag', 'day avg'],
    avg1hTitle: ['Mittel der letzten 4 MTUs; die jüngste MTU ist noch eine Schätzung', 'Mean of the last 4 MTUs; the latest MTU is still an estimate'],
    vsId: ['vs. Intraday', 'vs. intraday'], revSince: ['Seit', 'Since'], restOfDay: ['Rest des Tages Ø', 'rest of day avg'],
    revNone: ['Noch keine neuere Prognose als Day-Ahead. Die nächste kommt gegen 08:00.', 'No forecast newer than day-ahead yet. The next one is due at about 08:00.'],
    revToday: ['Nur für heute.', 'Today only.'],
    revOver: ['Für diesen Tag ist keine Viertelstunde mehr offen.', 'No quarter-hour of this day is still open.'],
    latestMinusDa: ['neueste Prognose − DA', 'latest forecast − DA'],
    revTitle: ['Prognose jetzt gegenüber …', 'Forecast now vs. …'],
    revMore: ['mehr Einspeisung', 'more output'], revLess: ['weniger', 'less'], revFrom: ['ab {t}', 'from {t}'],
    residualLoad: ['Residuallast', 'Residual load'], loadActMinusDa: ['Last Ist − DA', 'Load actual − DA'],
    physMinusSched: ['Phys. − Fahrplan', 'Phys. − schedule'], daSched: ['DA-Fahrplan', 'DA schedule'], bordersN: ['{n}/{m} Grenzen', '{n}/{m} borders'],
    ofWhichUnplanned: ['davon ungeplant', 'of which unplanned'], unplannedDelta: ['ungeplant Δ', 'unplanned Δ'],
    newChanged: ['neu/geändert 24 h: {n} ({m} ungeplant)', 'new/updated 24 h: {n} ({m} unplanned)'], incompleteFlag: ['⚠ unvollständig', '⚠ incomplete'],
    sysShort: ['System kurz', 'System short'], sysLong: ['System lang', 'System long'], balanced: ['ausgeglichen', 'balanced'],
    rebapPrel: ['reBAP (vorl.)', 'reBAP (prel.)'], officialAt: ['ENTSO-E {t}', 'ENTSO-E {t}'], prelim: ['vorläufig', 'preliminary'],
    excl: ['ohne', 'excl.'], tagShort: ['kurz', 'short'], tagLong: ['lang', 'long'],
    fromNrvTitle: ['Wert der Netzbetreiber (netztransparenz.de); der ENTSO-E-Wert (A86) folgt', 'TSO figure (netztransparenz.de); the ENTSO-E value (A86) follows'],
    fromA86Title: ['ENTSO-E-Wert (A86); bis zur Abrechnung vorläufig', 'ENTSO-E value (A86); preliminary until settlement'],
    h1Nowcast: ['letzte Stunde inkl. vorläufiger Viertelstunden', 'last hour incl. preliminary quarter-hours'], h1A86: ['letzte Stunde aus A86', 'last hour from A86'],
    operational: ['betrieblich', 'operational'], settled: ['abgerechnet', 'settled'], partlySettled: ['teils abgerechnet', 'partly settled'],
    operationalTitle: ['Betriebliche Werte der Netzbetreiber (netztransparenz.de); qualitätsgesicherte folgen nach etwa zwei Wochen', "TSOs' operational values (netztransparenz.de); quality-assured values follow after about two weeks"],
    settledTitle: ['Qualitätsgesicherte Werte der Netzbetreiber (netztransparenz.de)', "TSOs' quality-assured values (netztransparenz.de)"],
    // Panel description without netztransparenz (the page carries the netztransparenz one).
    sysLedeEntsoe: ['Deutschland gesamt, je Viertelstunde, aus ENTSO-E (ohne netztransparenz.de), dazu der Day-Ahead-Preis. Bis zur Abrechnung vorläufig, der reBAP geschätzt.',
      'Germany as a whole, per quarter-hour, from ENTSO-E (no netztransparenz.de), with the day-ahead price. Preliminary until settlement, the reBAP estimated.'],
    // chart heads and keys
    actual: ['Ist', 'Actual'], dayAhead: ['Day-Ahead', 'Day-ahead'], idFc: ['Intraday', 'Intraday'], latest: ['laufend', 'latest'],
    techRES: ['Wind und Solar', 'Wind and solar'], resDevTitle: ['Abweichung Ist − Day-Ahead', 'Error: actual − day-ahead'],
    aboveFc: ['über Prognose', 'above forecast'], belowFc: ['unter Prognose', 'below forecast'],
    loadAct: ['Last Ist', 'Load actual'], loadDa: ['Last Day-Ahead', 'Load day-ahead'], residAct: ['Residuallast Ist', 'Residual load actual'],
    residDa: ['Residuallast Day-Ahead', 'Residual load day-ahead'], loadTitle: ['Last und Residuallast', 'Load and residual load'],
    residDevTitle: ['Residuallast Ist − Day-Ahead', 'Residual load: actual − day-ahead'], higherFc: ['höher als Prognose', 'above forecast'], lowerFc: ['niedriger als Prognose', 'below forecast'],
    physical: ['Physisch', 'Physical'], daSchedule: ['Day-Ahead-Fahrplan', 'Day-ahead schedule'], totalSchedule: ['Gesamtfahrplan inkl. Intraday', 'Total schedule incl. intraday'],
    netImportAll: ['Netto-Import, alle Grenzen', 'Net import, all borders'], border: ['Grenze {b}', 'Border {b}'], flowNote: ['MW · + Import, − Export', 'MW · + import, − export'],
    outTitle: ['Nicht verfügbare Leistung', 'Unavailable capacity'],
    sysTitle: ['Systembilanz', 'System balance'], sysNote: ['MW · + lang, − kurz', 'MW · + long, − short'],
    sysNoteNtp: ['MW · + lang, − kurz · = −NRV-Saldo', 'MW · + long, − short · = −NRV balance'],
    priceDual: ['Ausgleichsenergiepreis', 'Imbalance price'], priceEst: [' · Schätzung der Netzbetreiber, Abrechnung folgt', ' · TSO estimate, settled price follows'],
    priceEstNtp: [' · Schätzung der Netzbetreiber (AEP-Schätzer)', ' · TSO estimate (AEP-Schätzer)'], priceSettled: [' · abgerechnet', ' · settled'],
    priceMixed: [' · teils abgerechnet, sonst Schätzung', ' · partly settled, otherwise estimate'],
    priceLong: ['Preis lang', 'Price long'], priceShort: ['Preis kurz', 'Price short'],
    regTitle: ['Regelenergie', 'Balancing energy'], regNote: ['MW · + = hochregeln (System kurz)', 'MW · + = upward regulation (system short)'], nrv: ['NRV-Saldo', 'NRV balance'], xb: ['über Grenzen', 'across borders'], domestic: ['Inland', 'domestic'], mfrrRuns: ['mFRR läuft', 'mFRR running'],
    // stat tiles
    since0: ['seit 00:00', 'since 00:00'],
    residNow: ['Residuallast jetzt', 'Residual load now'], loadFcErr: ['Lastprognosefehler', 'Load forecast error'], loadActMinusDaLong: ['Last Ist − Day-Ahead', 'load vs. day-ahead'],
    meanErr: ['Abweichung Ø', 'Mean error'], residSince0: ['Residuallast seit 00:00', 'residual, since 00:00'], peakLoad: ['Lastspitze', 'Peak load'],
    sysNow: ['Systembilanz jetzt', 'System balance now'], rebapNow: ['reBAP jetzt', 'reBAP now'], estimate: ['Schätzung', 'estimate'], final: ['abgerechnet', 'settled'],
    pricesTitle: ['reBAP und Day-Ahead', 'reBAP and day-ahead'],
    liveTitle: ['Systemlage live', 'Live system state'],
    liveNote: ['NRV-Saldo je Minute, letzte Stunde · MW · + lang, − kurz', 'NRV balance per minute, last hour · MW · + long, − short'],
    keyDead: ['±500 MW: kein Wert veröffentlicht', '±500 MW: no value published'], keyMissing: ['fehlt', 'missing'],
    liveError: ['Minutenwerte gerade nicht verfügbar', 'Minute values currently unavailable'],
    liveFrontier: ['gemeldet bis {t} · {d} min Verzug', 'published up to {t} · {d} min delay'],
    livePendingTip: ['{t} · noch nicht gemeldet', '{t} · not yet published'], liveMissingTip: ['{t} · fehlt', '{t} · missing'],
    liveDeadTip: ['{t} · zwischen −500 und +500 MW', '{t} · between −500 and +500 MW'],
    ampel_blue: ['blau', 'blue'], ampel_green: ['grün', 'green'], ampel_yellow: ['gelb', 'yellow'], ampel_red: ['rot', 'red'],
    ampelKey: ['Ampel {c} · {since}', 'Traffic light {c} · {since}'],
    ampelSince: ['seit {t}', 'since {t}'], ampelSinceOpen: ['seit spätestens {t}', 'since {t} or earlier'],
    ampelStale: ['Ampel veraltet (Stand {s})', 'Traffic light stale (as of {s})'], ampelNone: ['Ampel nicht verfügbar', 'Traffic light unavailable'],
    ampelTip: ['NRV-Saldo-Ampel der Netzbetreiber, Stand {s}: gleitendes 5-Minuten-Mittel des NRV-Saldos; blau bis ±500 MW, grün bis 60 %, gelb bis 80 % der dimensionierten Regelreserve (aFRR und mFRR), darüber rot.',
      'TSO NRV traffic light, as of {s}: 5-minute moving average of the NRV balance; blue up to ±500 MW, green up to 60 %, yellow up to 80 % of the dimensioned balancing reserve (aFRR and mFRR), red above.'],
    axisCut: [' · Achse begrenzt:', ' · axis limited:'],
    cutAt: [' {a} {name} {v} um {t}{n}', ' {a} {name} {v} at {t}{n}'], cutMore: [' ({n} Viertelstunden)', ' ({n} quarter-hours)'],
    rebapToday: ['reBAP heute', 'reBAP today'], avgMaxMin: ['Ø / Max / Min €/MWh', 'avg / max / min €/MWh'], regNow: ['Regelenergie jetzt', 'Balancing energy now'],
    // Tile labels for another day than today ('…Past' replaces '…' in tr()).
    since0Past: ['ganzer Tag', 'whole day'],
    residNowPast: ['Residuallast zuletzt', 'Residual load, last'], residSince0Past: ['Residuallast, ganzer Tag', 'residual, whole day'],
    sysNowPast: ['Systembilanz zuletzt', 'System balance, last'], rebapNowPast: ['reBAP zuletzt', 'reBAP, last'],
    rebapTodayPast: ['reBAP am Tag', 'reBAP for the day'], regNowPast: ['Regelenergie zuletzt', 'Balancing energy, last'],
    // tables
    thBorder: ['Grenze', 'Border'], thTotal: ['Gesamt', 'Total'], thNote: ['Hinweis', 'Note'], total: ['Summe', 'Total'],
    physSchedTitle: ['Pro Grenze: v. a. Ring-/Transitflüsse (Core: Fahrplan ist rechnerische Zerlegung). Summe: Ringflüsse heben sich auf; Rest = Redispatch/Countertrading, Regelenergie, Datenabweichungen – kein Handelssignal.',
      'Per border: mostly loop/transit flows (Core: the schedule is an arithmetic split). Total: loop flows cancel out; the rest is redispatch/countertrading, balancing, data differences – not a trading signal.'],
    flag0All: ['0 MW ganztägig – Ausfall/Wartung?', '0 MW all day – outage/maintenance?'], flag0Phys: ['0 MW physisch trotz Fahrplan', '0 MW physical despite schedule'],
    covOf: ['{name}: {n} von {m} Grenzen', '{name}: {n} of {m} borders'], totalSched: ['Gesamtfahrplan', 'Total schedule'],
    thUnavail: ['Nicht verfügbar', 'Unavailable'], thUnplanned: ['Ungeplant', 'Unplanned'], thPlanned: ['Geplant', 'Planned'], thUnplDelta: ['Ungeplant Δ 24 h', 'Unplanned Δ 24 h'],
    thActive: ['Aktive Meldungen', 'Active notices'], thData: ['Daten', 'Data'], unitPlant: ['Block- und Anlagenmeldungen', 'unit and plant notices'], unitOnly: ['Blockmeldungen', 'unit notices'],
    plantsWithout: [', davon {n} Anlagen ohne Blockmeldung', ', incl. {n} plants without a unit notice'], noDataFlag: ['keine Daten', 'no data'], noNotices: ['keine Meldungen', 'no notices'], complete: ['✓ vollständig', '✓ complete'],
    thPublished: ['Veröffentlicht', 'Published'], thPlant: ['Anlage', 'Plant'], thFuel: ['Brennstoff', 'Fuel'], thType: ['Art', 'Type'], thPeriod: ['Zeitraum', 'Period'],
    thNominal: ['Nenn-MW', 'Nominal MW'], thDuration: ['Dauer', 'Duration'], thReason: ['Grund', 'Reason'],
    unplanned: ['ungeplant', 'unplanned'], planned: ['geplant', 'planned'], unknown: ['unbekannt', 'unknown'], open: ['offen', 'open'],
    active: ['aktiv', 'active'], upcoming: ['kommt', 'upcoming'], ended: ['beendet', 'ended'],
    noRecent: ['Keine neuen oder geänderten Meldungen in den letzten 24 h.', 'No new or updated notices in the last 24 h.'],
    countNotices: ['{n} von {m} Meldungen · MW je Meldung, bei Überlappung nicht addierbar', '{n} of {m} notices · MW per notice, not additive where they overlap'],
    lt30: ['< 30 Tage', '< 30 days'], ge30: ['≥ 30 Tage', '≥ 30 days'],
  };
  // "jetzt", "heute", "seit 00:00" only for today; another selected day uses the '…Past' label.
  const otherDay = () => { const v = document.getElementById('day')?.value; return !!v && v !== new Date().toLocaleDateString('sv-SE', { timeZone: 'Europe/Berlin' }); };
  const tr = (key, vars) => {
    if (TXT[`${key}Past`] && otherDay()) key = `${key}Past`;
    const s = TXT[key] ? TXT[key][lang() === 'en' ? 1 : 0] : key;
    return vars ? s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? '') : s;
  };
  const AREA_NAMES = { '50HERTZ': '50Hertz', AMPRION: 'Amprion', TENNET_DE: 'TenneT', TRANSNETBW: 'TransnetBW' };
  const areaNames = (list) => (list || []).map((a) => AREA_NAMES[a] || a).join(', ');
  const BORDER_NAMES = { FR: 'FR', NL: 'NL', BE: 'BE', DK_1: 'DK1', DK_2: 'DK2', AT: 'AT', CH: 'CH', CZ: 'CZ', PL: 'PL', SE_4: 'SE4', NO_2: 'NO2' };
  const ZONE_NAMES = { DE_LU: 'DE-LU', FR: 'FR', NL: 'NL', BE: 'BE' };
  const OUT_ZONES = ['DE_LU', 'FR', 'NL', 'BE'];
  // ENTSO-E production types (API names are English; German shown in de).
  const FUEL_DE = { Biomass: 'Biomasse', Lignite: 'Braunkohle', 'Coal gas': 'Kokereigas', Gas: 'Erdgas', 'Hard coal': 'Steinkohle', Oil: 'Öl',
    'Oil shale': 'Ölschiefer', Peat: 'Torf', Geothermal: 'Geothermie', 'Pumped storage': 'Pumpspeicher', 'Run-of-river': 'Laufwasser',
    'Hydro reservoir': 'Speicherwasser', Marine: 'Meeresenergie', Nuclear: 'Kernenergie', 'Other RES': 'Sonstige erneuerbare', Solar: 'Solar',
    Waste: 'Abfall', 'Wind offshore': 'Wind offshore', 'Wind onshore': 'Wind onshore', Other: 'Sonstige', Battery: 'Batterie' };
  const fuel = (f) => esc((lang() === 'de' && FUEL_DE[f]) || f || '');
  const DOCS = { de: { A80: 'Blockmeldungen', A77: 'Anlagenmeldungen' }, en: { A80: 'Unit notices', A77: 'Plant notices' } };
  const STATES = {
    de: { ok: 'ok', partial: 'unvollständig', no_data: 'keine Daten', empty: 'keine Daten', error: 'Fehler', not_configured: 'nicht konfiguriert', fallback: 'Ersatzquelle' },
    en: { ok: 'ok', partial: 'incomplete', no_data: 'no data', empty: 'no data', error: 'error', not_configured: 'not configured', fallback: 'fallback source' },
  };
  const stateName = (v) => STATES[lang()][v] || v;
  const PANEL_NAMES = {
    de: { renewables: 'EE', load: 'Last', borders: 'Grenzen', outages: 'Kraftwerke', balancing: 'Systembilanz' },
    en: { renewables: 'RES', load: 'Load', borders: 'Borders', outages: 'Plants', balancing: 'System balance' },
  };
  // Parts of a panel as the server names them (document, then border or zone).
  const PART_NAMES = {
    'A75/A16': ['EE Ist', 'RES actual'], 'A69/A18': ['Aktuelle Prognose', 'Latest forecast'], 'A69/A40': ['Intraday-Prognose', 'Intraday forecast'],
    'A69/A01': ['Day-Ahead-Prognose', 'Day-ahead forecast'], 'A65/A16': ['Last Ist', 'Load actual'], 'A65/A01': ['Last-Prognose', 'Load forecast'],
    A11: ['Flüsse', 'Flows'], 'A09/A05': ['Fahrpläne', 'Schedules'], 'A09/A01': ['DA-Fahrpläne', 'DA schedules'], A80: ['Kraftwerke', 'Plants'], A77: ['Kraftwerke', 'Plants'],
  };
  const state = { data: {}, dayOf: {}, errors: {}, hidden: {}, zoom: {}, resTech: 'RES', timer: null, countdown: REFRESH_S, due: 0, followToday: true, loading: false };

  // ---------- formatting ----------
  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  const fmt = (v, nf = NF0) => (isNum(v) ? nf.format(v).replace('-', '−') : '—');  // typographic minus, as sgn()
  const sgn = (v, nf = NF0) => (isNum(v) ? (v > 0 ? '+' : v < 0 ? '−' : '±') + nf.format(Math.abs(v)) : '—');
  const mw = (v, signed = true) => (isNum(v) ? `${signed ? sgn(v) : fmt(v)}<small>MW</small>` : '—');
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const hhmm = (iso) => {
    if (!iso) return '—';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '—' : d.toLocaleTimeString(LOCALE(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Europe/Berlin' });
  };
  const dayTime = (iso) => {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toLocaleString(LOCALE(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Europe/Berlin' });
  };
  const todayBerlin = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Europe/Berlin' });
  // "MTU 17:30 · 40 min alt": age = now − end of that quarter-hour. The status
  // bar only says when the SERVER built the panel; this says how old the data is.
  const ageText = (end) => {
    const mins = Math.round((Date.now() - end) / 60e3);
    return Number.isFinite(mins) && mins >= 0 ? tr('minAgo', { n: mins }) : '';
  };
  const mtu = (iso) => {
    if (!iso) return 'MTU —';
    const live = ($('day').value || todayBerlin()) === todayBerlin();
    const end = Date.parse(iso) + 900e3;
    // data-end lets tick() keep the age current between panel reloads.
    return live && Number.isFinite(end)
      ? `MTU ${hhmm(iso)} <span class="muted age" data-end="${end}" title="${tr('minAgoTitle')}">${ageText(end)}</span>`
      : `MTU ${hhmm(iso)}`;
  };
  // Parts shown with an older answer: one text per kind, borders and zones listed, oldest time.
  function keptTexts(kept) {
    const groups = {};
    (kept || []).forEach((k) => {
      const [doc, where] = k.part.split('|');
      const g = (groups[`${(PART_NAMES[doc] || [doc, doc])[lang() === 'en' ? 1 : 0]}${k.since ? '' : '|missing'}`] ||= { where: new Set(), since: k.since });
      if (where) g.where.add(where.split('>').filter((a) => a !== 'DE_LU' || !where.includes('>')).map((a) => BORDER_NAMES[a] || ZONE_NAMES[a] || a).join(''));
      if (k.since && k.since < g.since) g.since = k.since;
    });
    return Object.entries(groups).map(([label, g]) => {
      const p = [label.split('|')[0], [...g.where].join(', ')].filter(Boolean).join(' ');
      return g.since ? tr('keptAt', { p, t: hhmm(g.since) }) : tr('keptMissing', { p });
    });
  }
  const keptFlag = (kept) => keptTexts(kept).map((t) => `<span class="flag" title="${esc(tr('keptInfo'))}">⚠ ${esc(t)}</span>`).join('');
  // Unchanged content is not downloaded again; the server says when it last checked.
  const checkedAt = (name, iso) => {
    const c = isLive() ? state.checked?.[name] : null;
    return c && (!iso || Date.parse(c) > Date.parse(iso)) ? c : iso;
  };
  const refreshAges = () => document.querySelectorAll('.age[data-end]').forEach((el) => { el.textContent = ageText(Number(el.dataset.end)); });
  const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  // Plotly ignores UTC offsets in date strings. Berlin wall-clock strings would
  // collide on the DST fall-back day (02:00–02:59 happens twice) and draw two
  // MTUs on top of each other. So x is plotted in UTC; tick labels and the
  // hover time are rendered in Europe/Berlin (see timeTicks / mtuLabel).
  const utcX = (iso) => new Date(iso).toISOString().slice(0, 19);
  const xs = (pts) => (pts || []).map((p) => utcX(p.t));
  const ys = (pts) => (pts || []).map((p) => p.v);
  const BERLIN_PARTS = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Europe/Berlin', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  const berlinParts = (d) => Object.fromEntries(BERLIN_PARTS.formatToParts(d).filter((p) => p.type !== 'literal').map((p) => [p.type, p.value]));
  const berlinLabel = (x) => {
    const d = new Date(`${x}Z`);
    // MEZ/MESZ (CET/CEST) suffix keeps the repeated hour on the DST fall-back day unambiguous.
    return d.toLocaleString(LOCALE(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Europe/Berlin', timeZoneName: 'short' });
  };
  // An MTU as its delivery interval, like ENTSO-E and EPEX write it: "30.11., 14:00–14:15 MEZ".
  const mtuLabel = (ms, step) => {
    const e = berlinParts(new Date(ms + step));
    return berlinLabel(utcX(ms)).replace(/(\d{2}:\d{2})/, `$1–${e.hour}:${e.minute}`);
  };
  // Start and end (ms) of the selected Berlin delivery day; 23 or 25 h on DST days.
  function dayBounds(day) {
    const [y, m, dd] = day.split('-').map(Number);
    let lo = null;
    for (let t = Date.UTC(y, m - 1, dd) - 3 * 3600e3; t <= Date.UTC(y, m - 1, dd) + 27 * 3600e3; t += 900e3) {
      const p = berlinParts(new Date(t)), inDay = `${p.year}-${p.month}-${p.day}` === day;
      if (inDay && lo === null) lo = t;
      if (!inDay && lo !== null) return [lo, t];
    }
    return [lo, null];
  }
  // Every full `stepH` hours of the selected Berlin delivery day, as UTC x values.
  function timeTicks(day, stepH) {
    const [y, m, dd] = day.split('-').map(Number);
    const vals = [], text = [];
    for (let t = Date.UTC(y, m - 1, dd) - 3 * 3600e3; t <= Date.UTC(y, m - 1, dd) + 27 * 3600e3; t += 900e3) {
      const p = berlinParts(new Date(t));
      if (`${p.year}-${p.month}-${p.day}` !== day || p.minute !== '00' || Number(p.hour) % stepH) continue;
      vals.push(new Date(t).toISOString().slice(0, 19));
      text.push(`${p.hour}:00`);
    }
    return { tickmode: 'array', tickvals: vals, ticktext: text };
  }
  // The hover is not Plotly's: its unified hover lists, for every trace, the
  // point NEAREST to the cursor, so a series that ends at 14:00 showed its
  // 14:00 value at 14:15, 14:30 and 14:45, and its swatches were glyphs. The
  // charts keep a table of their MTUs [t, t+step) with the value each series
  // holds there (an hourly value in all four of its MTUs; no value, no row),
  // and the hover section below shows the MTU under the cursor from it.
  // Points a step line adds only for drawing (see stepped()); never in a tooltip or the x range.
  const drawOnly = (t) => new Set(t.meta?.drawOnly || []);
  // Resolution of a series: its smallest spacing (15 min if it has one point).
  function stepOf(ms) {
    let step = Infinity;
    for (let i = 1; i < ms.length; i++) if (ms[i] - ms[i - 1] > 0) step = Math.min(step, ms[i] - ms[i - 1]);
    return Number.isFinite(step) ? step : 900e3;
  }
  // Real points of a trace as {ms, i}, sorted, and its step.
  function realPoints(t) {
    const skip = drawOnly(t), pts = [];
    (t.x || []).forEach((x, i) => {
      if (skip.has(i) || t.y?.[i] === null || t.y?.[i] === undefined) return;
      pts.push({ ms: Date.parse(`${x}Z`), i });
    });
    pts.sort((a, b) => a.ms - b.ms);
    return { pts, step: t.meta?.step || stepOf(pts.map((p) => p.ms)) };
  }
  const decimalsOf = (tpl) => Number(((tpl || '').match(/\.(\d+)f/) || [0, 0])[1]);
  function hoverValue(t, i) {
    const tpl = t.hovertemplate || '';
    if (tpl.includes('%{customdata}')) return String(t.customdata?.[i] ?? '');
    const dec = decimalsOf(tpl);
    const unit = (tpl.match(/%\{y[^}]*\}(.*)$/) || [0, ''])[1];
    return `${Number(t.y[i]).toLocaleString(LOCALE(), { minimumFractionDigits: dec, maximumFractionDigits: dec })}${unit}`;
  }
  // The point of a series whose MTU [ms, ms+step) contains `a`, or null.
  function pointAt({ pts, step }, a) {
    let lo = 0, hi = pts.length - 1, hit = null;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (pts[mid].ms <= a) { hit = pts[mid]; lo = mid + 1; } else hi = mid - 1;
    }
    return hit && a < hit.ms + step ? hit : null;
  }
  // MTU table of a chart: the start of every MTU some series covers (at the
  // finest resolution), and per MTU the shown series' values with their swatch.
  function mtuTable(traces) {
    const series = [];
    let fine = Infinity;
    traces.forEach((t) => {
      if (t.meta?.decor) return;  // edge marks of a limited axis: not data
      const r = realPoints(t);
      if (!r.pts.length) return;
      fine = Math.min(fine, r.step);
      const bar = t.type === 'bar';
      series.push(Object.assign(r, { t,
        shown: t.visible !== false && t.visible !== 'legendonly' && !!t.name,
        sw: { kind: bar ? 'bar' : 'line', dash: t.line?.dash,
          color: (bar ? t.marker?.color : t.line?.color) || cssVar('--text-2') } }));
    });
    if (!series.length) return null;
    const starts = new Set();
    series.forEach((r) => r.pts.forEach((p) => { for (let m = p.ms; m < p.ms + r.step; m += fine) starts.add(m); }));
    const vals = new Map();
    [...starts].sort((u, v) => u - v).forEach((m) => {
      const rows = [];
      series.forEach((r) => {
        const p = r.shown && pointAt(r, m);
        if (p) rows.push({ name: r.t.name, text: hoverValue(r.t, p.i), sw: r.sw });
      });
      vals.set(m, rows);
    });
    return { starts: [...vals.keys()], fine, vals };
  }
  const toMap = (pts) => new Map((pts || []).map((p) => [p.t, p.v]));
  const diff = (a, b) => {
    const mb = toMap(b);
    return (a || []).filter((p) => mb.has(p.t)).map((p) => ({ t: p.t, v: p.v - mb.get(p.t) }));
  };

  // ---------- v5.9: bridged MTUs ----------
  // "... Fill" series hold the MTUs ENTSO-E has no German total for yet
  // (control-area sum, one area possibly estimated). They are drawn as a
  // dotted continuation of the official line and as lighter bars.
  // The dotted line starts at the last official point so the two join; that
  // point is drawing only (meta.drawOnly), the hover lists it under "Ist".
  const fillLine = (official, fill, name, color) => {
    const last = (official || []).filter((q) => isNum(q.v)).slice(-1);
    const t = line([...last, ...(fill || [])], name, color, 'dot');
    if (last.length && (fill || []).length) t.meta.drawOnly.push(0);
    return t;
  };
  // Behind the bridged MTUs, whole MTUs [first, last + step] like the bars.
  const prelimBand = (fill) => {
    if (!(fill || []).length) return [];
    const ms = fill.map((q) => Date.parse(q.t));
    const x0 = ms[0], x1 = ms.at(-1) + stepOf(ms);
    return [{ type: 'rect', layer: 'below', xref: 'x', yref: 'paper', x0: utcX(x0), x1: utcX(x1), y0: 0, y1: 1,
      fillcolor: cssVar('--line-soft'), opacity: 0.8, line: { width: 0 } }];
  };
  // Tile / chip text for a panel's gapfill block.
  const gapWho = (g) => ((g?.estimated_areas || []).length ? tr('estOf', { a: areaNames(g.estimated_areas) }) : tr('areaSum'));
  function gapChip(g) {
    const lag = Object.entries(g?.lagging || {});
    if (!lag.length) return '';
    const since = lag.map(([, t]) => t).filter(Boolean).sort()[0];
    const names = areaNames(lag.map(([a]) => a));
    // "since" = end of the last quarter-hour the area delivered.
    const head = since ? tr('lagSince', { a: names, t: hhmm(new Date(Date.parse(since) + 900e3).toISOString()) }) : tr('lagNone', { a: names });
    return chip(`${head} · ${g.state === 'filled' ? tr('thenEst') : tr('thenStale')}`, 'warn', tr('lagInfo'));
  }
  const approx = (est) => (est ? '<span class="approx" aria-hidden="true">≈</span>' : '');

  // ---------- signal tiles ----------
  function setSig(id, { value, sub = '', foot = '', tag = null }) {
    const el = $(id);
    el.querySelector('[data-value]').innerHTML = value;
    el.querySelector('[data-sub]').innerHTML = sub;
    el.querySelector('[data-foot]').innerHTML = foot;
    const t = el.querySelector('[data-tag]');
    t.className = 'tag' + (tag ? ' ' + tag.cls : '');
    t.textContent = tag ? tag.text : '';
    t.classList.toggle('hidden', !tag);
  }
  const deltas = (c, unit = 'MW') => (c ? `<span class="deltas"><span>Δ15m <b>${sgn(c.d15_mw)}</b></span><span>Δ60m <b>${sgn(c.d60_mw)}</b></span></span>` : '');

  function chip(text, cls = '', title = '') {
    const ico = cls === 'ok' ? '✓' : cls === 'warn' ? '!' : cls === 'bad' ? '×' : '·';
    return `<span class="chip ${cls}" title="${esc(title)}"><span class="ico">${ico}</span>${esc(text)}</span>`;
  }
  const stateCls = (s) => (s === 'ok' || s === 'complete' ? 'ok' : s === 'partial' || s === 'not_configured' || s === 'no_data' || s === 'empty' || s === 'fallback' ? 'warn' : 'bad');

  // ---------- chart helpers ----------
  const PLOT_CFG = { displayModeBar: false, responsive: true };
  function baseLayout(extra = {}) {
    const text2 = cssVar('--text-2'), grid = cssVar('--line-soft'), muted = cssVar('--muted');
    return Object.assign({
      paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
      font: { color: text2, size: 11, family: 'Inter, system-ui, sans-serif' },
      margin: { l: 56, r: 12, t: 8, b: 30 },
      showlegend: false,  // keys live in the HTML chart head
      hovermode: false,  // hover is drawn by the hover section, not Plotly
      barcornerradius: 2,
      xaxis: { type: 'date', tickformat: '%H:%M', hoverformat: '%d.%m. %H:%M', gridcolor: grid, linecolor: grid, zeroline: false, color: muted },
      // No fixed tick format: a narrow range (reBAP 188-190) would print 189 twice; 'none' keeps 20.000 instead of 20k.
      yaxis: { gridcolor: grid, zerolinecolor: cssVar('--line'), ticksuffix: '', color: muted, separatethousands: true, exponentformat: 'none', fixedrange: true },
      separators: lang() === 'en' ? '.,' : ',.',
    }, extra);
  }
  // Step lines: a point holds its value for one MTU. With shape 'hv' the last
  // point of a series (or of a run before a missing MTU) would draw no step,
  // and a missing MTU would be bridged by the previous value. So each run is
  // closed with a point at the end of its last MTU and, before a missing MTU,
  // broken with a null. The step is the series' own resolution (smallest
  // spacing), so hourly series stay whole. Those added points are listed in
  // meta.drawOnly: drawing only, never in a tooltip or the x range; the step
  // is kept in meta.step.
  function stepped(pts) {
    const real = (pts || []).filter((p) => p.v !== null && p.v !== undefined);
    const t = real.map((p) => Date.parse(p.t));
    const step = stepOf(t);
    const x = [], y = [], added = [];
    const add = (ms, v) => { added.push(x.length); x.push(utcX(ms)); y.push(v); };
    real.forEach((p, i) => {
      if (i && t[i] - t[i - 1] > step) { add(t[i - 1] + step, real[i - 1].v); add(t[i - 1] + step, null); }
      x.push(utcX(p.t)); y.push(p.v);
    });
    if (real.length) add(t[t.length - 1] + step, real[real.length - 1].v);
    return { x, y, meta: { drawOnly: added, step } };
  }
  const line = (pts, name, color, dash = 'solid', yaxis = 'y', extra = {}) => Object.assign({
    type: 'scatter', mode: 'lines', ...stepped(pts), name, yaxis,
    line: { color, width: 2, dash, shape: 'hv' }, hovertemplate: `%{y:,.0f} MW`,
  }, extra);
  // prelim: Set of timestamps whose bars are preliminary. Same traces with
  // per-point opacity (no extra traces, so every bar keeps its width and
  // position); the chart adds a quiet "vorläufig" band behind them.
  const PRELIM_OPACITY = 0.55;
  const bars = (pts, yaxis = 'y', unit = 'MW', names = [tr('aboveFc'), tr('belowFc')], prelim = null) => {
    const pos = cssVar('--pos'), neg = cssVar('--neg');
    // Exact zeros belong to neither side (e.g. A86 "balanced"); they would be invisible anyway.
    const p = (pts || []).map((q) => ({ t: q.t, v: q.v > 0 ? q.v : null }));
    const n = (pts || []).map((q) => ({ t: q.t, v: q.v < 0 ? q.v : null }));
    const isPre = (q) => !!prelim && prelim.has(q.t);
    // A bar fills its own MTU [t, t+step) like the step lines above it. By
    // default Plotly centres a bar on t and, with two traces, puts them side
    // by side, so "above" bars sat in the previous MTU. An MTU has only one
    // of the two (the other is null), so both share the same slot.
    const step = stepOf((pts || []).filter((q) => isNum(q.v)).map((q) => Date.parse(q.t)));
    const trace = (arr, color, label) => ({
      type: 'bar', x: xs(arr), y: ys(arr), name: label, yaxis,
      offset: step * 0.075, width: step * 0.85, meta: { step },
      // Pre-formatted (de-DE, explicit sign): Plotly's '%{y:+,.0f}' is not applied in unified hover and printed raw values like '-58.431'.
      customdata: arr.map((q) => `${sgn(q.v)} ${unit}${isPre(q) ? ` · ${tr('prelim')}` : ''}`),
      hovertemplate: '%{customdata}',
      marker: prelim ? { color, opacity: arr.map((q) => (isPre(q) ? PRELIM_OPACITY : 1)) } : { color },
    });
    return [trace(p, pos, names[0]), trace(n, neg, names[1])];
  };
  // Each panel stacks single charts, each with an HTML head (title, unit,
  // keys). Charts of one panel share the x range and zoom together.
  function plot(id, traces, layout, { xLabels = true, range = null } = {}) {
    const el = $(id);
    if (!traces.some((t) => t.x && t.x.length)) {
      if (window.Plotly) Plotly.purge(el);
      delete el.dataset.sync;
      delete el.dataset.snap;
      el._hov = null;
      el.innerHTML = `<div class="empty">${tr('noData')}</div>`;
      return;
    }
    if (el.querySelector('.empty')) el.innerHTML = '';
    // The day of the data drawn (it can lag the picker while a new day loads).
    const day = state.data[CHART_OWNER[id]]?.date || $('day').value || todayBerlin();
    el.dataset.narrow = String(isNarrow(el));
    const hidden = state.hidden[id];
    if (hidden) traces.forEach((t) => { if (hidden.has(t.name)) t.visible = false; });
    // Tick spacing follows the plot area, not the card: 6 labels need ~40 px each.
    const m = layout.margin || {};
    const plotW = (el.clientWidth || 800) - (m.l ?? 56) - (m.r ?? 12);
    const ticks = timeTicks(day, plotW < 240 ? 6 : plotW < 490 ? 4 : 2);
    // Every chart shows the whole delivery day, so charts line up and a day
    // that has just begun is not stretched over two quarter-hours. Data
    // outside the day (none expected) would still be shown.
    const [d0, d1] = dayBounds(day);
    if (d0 !== null && d1 !== null) {
      const r = range ? range.map((x) => Date.parse(`${x}Z`)) : [d0, d1];
      range = [utcX(Math.min(r[0], d0)), utcX(Math.max(r[1], d1))];
    }
    // A zoom (kept per chart group) survives the refreshes of the same day.
    const zoom = state.zoom[groupOf(id)[0]];
    if (zoom) range = zoom;
    layout.xaxis = Object.assign({}, layout.xaxis, ticks, { showticklabels: xLabels },
      range ? { range, autorange: false } : {});
    if (!xLabels) layout.margin = Object.assign({}, m, { b: 6 });
    el._mtu = mtuTable(traces);
    Plotly.react(el, traces, layout, PLOT_CFG).then(() => { syncZoom(el); bindHover(el); });
  }
  // reBAP can reach thousands of €/MWh in single quarter-hours (or fall as
  // far below zero); one such value would squash the rest of the day into a
  // flat line. So the y axis covers the bulk of the values: their 10–90 %
  // range, widened by 1.5 times its width (at least 50 €/MWh) to each side.
  // Only what lies beyond is cut off: the line leaves the chart, a triangle
  // marks the quarter-hour at the edge and the head names the extreme value.
  // The hover box always shows the true value. Nothing beyond: Plotly's range.
  const CUT_Q = [0.1, 0.9], CUT_WIDEN = 1.5, CUT_MIN_SPREAD = 50;
  function priceAxis(id, traces) {
    const none = { range: null, marks: [], note: '' };
    const hidden = state.hidden[id] || new Set();
    const pts = [];
    traces.forEach((t) => {
      if (hidden.has(t.name)) return;
      const { pts: real, step } = realPoints(t);
      real.forEach((p) => pts.push({ t, ms: p.ms, step, v: t.y[p.i] }));
    });
    const v = pts.map((p) => p.v).sort((a, b) => a - b);
    if (v.length < 8) return none;
    const q = (f) => v[Math.round(f * (v.length - 1))];
    const w = Math.max(q(CUT_Q[1]) - q(CUT_Q[0]), CUT_MIN_SPREAD);
    const lim = [q(CUT_Q[0]) - CUT_WIDEN * w, q(CUT_Q[1]) + CUT_WIDEN * w];
    const over = pts.filter((p) => p.v > lim[1]), under = pts.filter((p) => p.v < lim[0]);
    if (!over.length && !under.length) return none;
    const lo = under.length ? lim[0] : v[0], hi = over.length ? lim[1] : v.at(-1);
    const pad = (hi - lo) * 0.06;
    const mark = (list, y, symbol) => (list.length ? [{
      type: 'scatter', mode: 'markers', x: list.map((p) => utcX(p.ms + p.step / 2)), y: list.map(() => y),
      marker: { symbol, size: 8, color: list.map((p) => p.t.line.color) }, cliponaxis: false, hoverinfo: 'skip', meta: { decor: true },
    }] : []);
    const note = (list, arrow, pick) => {
      if (!list.length) return '';
      const x = list.reduce((a, b) => (pick(b.v, a.v) ? b : a));
      return tr('cutAt', { a: arrow, name: esc(x.t.name), v: `<b>${fmt(x.v, NF2)}</b>`, t: hhmm(new Date(x.ms).toISOString()),
        n: list.length > 1 ? tr('cutMore', { n: list.length }) : '' });
    };
    return {
      range: [lo - pad, hi + pad],
      marks: [...mark(over, hi + pad * 0.55, 'triangle-up'), ...mark(under, lo - pad * 0.55, 'triangle-down')],
      note: tr('axisCut') + [note(over, '↑', (b, a) => b > a), note(under, '↓', (b, a) => b < a)].filter(Boolean).join(','),
    };
  }
  const NARROW_PX = 560;
  const isNarrow = (el) => (el.clientWidth || 800) < NARROW_PX;
  // Common x range of one panel's charts (bars are centred on the MTU start).
  // From the start of the first MTU to the end of the last one, so the last
  // step and the last bar are shown whole.
  function xRange(...lists) {
    let lo = Infinity, hi = -Infinity;
    lists.flat().forEach((t) => {
      const { pts, step } = realPoints(t);
      if (!pts.length) return;
      lo = Math.min(lo, pts[0].ms);
      hi = Math.max(hi, pts.at(-1).ms + step);
    });
    return Number.isFinite(lo) ? [utcX(lo), utcX(hi)] : null;
  }
  // Drag to zoom the time axis; the charts of one panel follow each other,
  // double-click resets. The zoom is kept in state, so refreshes keep it.
  const SYNC = [['chRes', 'chResDiff'], ['chLoad', 'chLoadDiff'], ['chSys', 'chRebap', 'chReg']];
  const groupOf = (id) => SYNC.find((g) => g.includes(id)) || [id];
  let syncing = false;
  // ---------- hover ----------
  // One MTU is hovered at a time per panel: the one under the cursor (or
  // finger). It is shaded in every chart of the panel. With a mouse each
  // chart shows a box with the interval and its values, swatches as in the
  // legend; on touch screens there is no box (it would sit under the
  // finger): the values appear in the chart heads instead, like a live
  // legend. A horizontal drag scrubs, a vertical one scrolls.
  const TOUCH = window.matchMedia?.('(hover: none)').matches ?? false;
  // Start of the MTU of grid g that contains ms, or null (gap, outside).
  function mtuAt(g, ms) {
    if (!g || !Number.isFinite(ms)) return null;
    let lo = 0, hi = g.starts.length - 1, start = null;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (g.starts[mid] <= ms) { start = g.starts[mid]; lo = mid + 1; } else hi = mid - 1;
    }
    return start !== null && ms < start + g.fine ? start : null;
  }
  const SVGNS = 'http://www.w3.org/2000/svg';
  // A quiet band over [start, start+fine), behind the data.
  function drawBand(el) {
    const fl = el._fullLayout, layer = el.querySelector('.main-svg .cartesianlayer');
    let r = el.querySelector('rect.mtu-band');
    if (!el._hov || !fl || !layer) { r?.remove(); return; }
    const xa = fl.xaxis, ya = fl.yaxis;
    const x0 = Math.max(0, xa.c2p(el._hov.start)), x1 = Math.min(xa._length, xa.c2p(el._hov.start + el._mtu.fine));
    if (!(x1 > x0)) { r?.remove(); return; }
    if (!r) { r = document.createElementNS(SVGNS, 'rect'); r.setAttribute('class', 'mtu-band'); }
    if (r.parentNode !== layer || layer.firstChild !== r) layer.insertBefore(r, layer.firstChild);
    // At phone width an MTU is ~3 px: keep it visible.
    const w = Math.max(x1 - x0, 2);
    r.setAttribute('x', xa._offset + x0); r.setAttribute('y', ya._offset);
    r.setAttribute('width', w); r.setAttribute('height', ya._length);
    r.classList.toggle('thin', x1 - x0 < 6);
  }
  // Live legend (touch): interval next to the title, each series' value at
  // its key; a series without a key (e.g. reBAP) next to the interval. The
  // slots are always there, as wide as their widest value of the day, so
  // the head never reflows and the chart does not move under the finger.
  // Widest of `texts` as rendered in a slot of class cls under parent (hidden probe).
  function slotPx(parent, cls, texts) {
    const m = Object.assign(document.createElement('span'), { className: cls });
    m.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap;min-width:0';
    parent.append(m);
    let w = 0;
    for (const t of texts) { m.textContent = t; w = Math.max(w, m.getBoundingClientRect().width); }
    m.remove();
    return Math.ceil(w) + 1;
  }
  function headValues(el) {
    const h = el.previousElementSibling, g = el._mtu;
    if (!h?.classList.contains('chead') || !g) return;
    h.querySelectorAll('.kv, .hvt, .kvx').forEach((n) => n.remove());
    const cur = new Map((el._hov ? g.vals.get(el._hov.start) || [] : []).map((r) => [r.name, r.text]));
    const ct = h.querySelector('.ct');
    if (!ct) return;
    // Slot widths are measured once per render (g is rebuilt by plot()).
    const widths = (g.slotPx ||= new Map());
    const span = (cls, parent, text, texts, key) => {
      if (!widths.has(key)) widths.set(key, slotPx(parent, cls, texts));
      // an empty slot keeps its line height (no-break space), else its row would collapse
      const n = Object.assign(document.createElement('span'), { className: cls, textContent: text || '\u00a0' });
      n.style.minWidth = `${widths.get(key)}px`;
      parent.append(n);
    };
    const names = new Map();  // series -> all its values of the day
    g.vals.forEach((rows) => rows.forEach(({ name, text }) => { if (!names.has(name)) names.set(name, new Set()); names.get(name).add(text); }));
    span('hvt', ct, el._hov ? mtuLabel(el._hov.start, g.fine).replace(/^.*?(\d{2}:\d{2}–\d{2}:\d{2}).*$/, '$1') : '', ['00:00–00:00', '23:45–00:00'], 'hvt');
    const keyed = new Set();
    h.querySelectorAll('.key[data-name]').forEach((k) => {
      const name = k.dataset.name;
      keyed.add(name);
      if (names.has(name)) span('kv', k, cur.get(name) ?? '', names.get(name), `kv|${name}`);
    });
    names.forEach((widest, name) => {
      if (!keyed.has(name)) span('kvx', ct, cur.has(name) ? `${name} ${cur.get(name)}` : '', [...widest].map((t) => `${name} ${t}`), `kvx|${name}`);
    });
  }
  // Mouse: the box beside the shaded MTU, right of it unless there is no
  // room; at the cursor's height in the hovered chart, centred in partners.
  function drawTip(el) {
    let tip = el.querySelector(':scope > .mtu-tip');
    const fl = el._fullLayout, g = el._mtu;
    if (!el._hov || !fl || !g) { tip?.remove(); return; }
    if (!tip) { tip = Object.assign(document.createElement('div'), { className: 'mtu-tip' }); el.append(tip); }
    const { start, y } = el._hov;
    tip.innerHTML = `<b>${esc(mtuLabel(start, g.fine))}</b>` + (g.vals.get(start) || []).map((r) =>
      `<span class="sw">${swatch(r.sw)}</span><span>${esc(r.name)}</span><span class="v">${esc(r.text)}</span>`).join('');
    const xa = fl.xaxis, sz = fl._size, w = tip.offsetWidth, h = tip.offsetHeight;
    const x0 = xa._offset + xa.c2p(start), x1 = xa._offset + xa.c2p(start + g.fine);
    let left = x1 + 10;
    if (left + w > el.clientWidth - 2) left = x0 - 10 - w;
    const top = Math.min(Math.max((y ?? sz.t + sz.h / 2) - h / 2, 0), Math.max(sz.t + sz.h - h, 0));
    Object.assign(tip.style, { left: `${Math.max(left, 0)}px`, top: `${top}px` });
  }
  function showMtu(el, start, y) {
    if (el._hov?.start === start && el._hov.y === y) return;
    el._hov = { start, y };
    drawBand(el);
    if (TOUCH) headValues(el); else drawTip(el);
  }
  function hideMtu(el) {
    if (!el._hov) return;
    el._hov = null;
    drawBand(el);
    if (TOUCH) headValues(el); else drawTip(el);
  }
  // The hovered MTU in el and in the other charts of its panel. A partner
  // shows its own MTU that contains `start`; none there, nothing shown.
  function showGroup(el, start, y) {
    showMtu(el, start, y);
    groupOf(el.id).forEach((o) => {
      const p = $(o);
      if (o === el.id || !p?._mtu || !p._fullLayout) return;
      const s = mtuAt(p._mtu, start);
      if (s === null) hideMtu(p); else showMtu(p, s);
    });
  }
  function hideGroup(el) {
    groupOf(el.id).forEach((o) => { if ($(o)) hideMtu($(o)); });
  }
  function bindHover(el) {
    if (TOUCH) { scrubber(el); return; }
    // DOM listeners survive Plotly.purge (same element), Plotly's (el.on) do not.
    if (!el._mouseBound) {
      el._mouseBound = true;
      el.addEventListener('mousemove', (e) => {
        const drag = el.querySelector('.nsewdrag');
        // no hover while a zoom box is dragged or outside the plot area
        if (e.buttons || !drag || !el._mtu || !el._fullLayout) { hideGroup(el); return; }
        const r = drag.getBoundingClientRect();
        if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) { hideGroup(el); return; }
        const start = mtuAt(el._mtu, el._fullLayout.xaxis.p2c(e.clientX - r.left));
        if (start === null) hideGroup(el);
        else showGroup(el, start, e.clientY - el.getBoundingClientRect().top);
      });
      el.addEventListener('mouseleave', () => hideGroup(el));
    }
    // A redraw (refresh, zoom, resize) moves the axes: place band and box again.
    if (!el.dataset.snap && el.on) {
      el.dataset.snap = '1';
      el.on('plotly_afterplot', () => { drawBand(el); drawTip(el); });
    }
  }
  // Touch: a transparent layer over the plot area takes the finger, so
  // Plotly neither zooms nor shows its box there. touch-action: pan-y
  // leaves vertical swipes to the page.
  function scrubber(el) {
    const place = () => {
      const fl = el._fullLayout;
      let ov = el.querySelector(':scope > .scrub');
      if (!fl) return;
      if (!ov) {
        ov = document.createElement('div');
        ov.className = 'scrub';
        const at = (e) => {
          const start = mtuAt(el._mtu, el._fullLayout.xaxis.p2c(e.clientX - ov.getBoundingClientRect().left));
          if (start === null) hideGroup(el); else showGroup(el, start);
        };
        ov.addEventListener('pointerdown', at);
        ov.addEventListener('pointermove', (e) => { if (e.pointerType !== 'mouse' || e.buttons) at(e); });
        el.append(ov);
      }
      const sz = fl._size;
      Object.assign(ov.style, { left: `${sz.l}px`, top: `${sz.t}px`, width: `${sz.w}px`, height: `${sz.h}px` });
      drawBand(el);
      headValues(el);  // the head is rebuilt on every render
    };
    place();
    if (!el.dataset.snap && el.on) { el.dataset.snap = '1'; el.on('plotly_afterplot', place); }
  }
  // Touch: a tap outside the charts clears the hovered MTU everywhere.
  if (TOUCH) document.addEventListener('pointerdown', (e) => {
    if (e.target.closest?.('.scrub')) return;
    SYNC.flat().concat(['chFlow', 'chOut']).forEach((id) => { const el = $(id); if (el?._hov) hideMtu(el); });
  });
  function syncZoom(el) {
    if (el.dataset.sync || !el.on) return;
    el.dataset.sync = '1';
    const group = groupOf(el.id);
    el.on('plotly_relayout', (ev) => {
      if (syncing) return;
      const r = 'xaxis.range[0]' in ev ? [ev['xaxis.range[0]'], ev['xaxis.range[1]']] : ev['xaxis.range'] || null;
      if (!r) return;
      state.zoom[group[0]] = r;
      syncing = true;
      Promise.all(group.filter((o) => o !== el.id && $(o)?.data).map((o) => Plotly.relayout($(o), { 'xaxis.range': r })))
        .finally(() => { syncing = false; });
    });
    el.on('plotly_doubleclick', () => {
      delete state.zoom[group[0]];
      RENDER[CHART_OWNER[el.id]]?.();
    });
  }

  // ---------- chart heads ----------
  // Title + unit on the left, keys on the right; line keys show the real
  // dash pattern and toggle their series. Wraps on phones like any text.
  const DASH = { solid: '', dash: '5 3', dot: '0.5 3.5', dashdot: '6 3 0.5 3' };
  function swatch(k) {
    if (k.kind === 'tri') {
      return `<svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M1 1.5H9L5 9Z" fill="${k.color}"/></svg>`;
    }
    if (k.kind === 'bar') {
      return `<svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><rect width="10" height="10" rx="2" fill="${k.color}" fill-opacity="${k.opacity ?? 1}"/></svg>`;
    }
    const dash = DASH[k.dash || 'solid'];
    return `<svg width="22" height="10" viewBox="0 0 22 10" aria-hidden="true"><line x1="2" y1="5" x2="20" y2="5" stroke="${k.color}" stroke-width="2" stroke-linecap="round"${dash ? ` stroke-dasharray="${dash}"` : ''}/></svg>`;
  }
  const lk = (name, color, dash = 'solid') => ({ name, color, dash });
  const bk = (name, color, opacity = 1) => ({ name, color, opacity, kind: 'bar', toggle: false });
  function head(id, title, note = '', keys = []) {
    const el = $(id);
    let h = el.previousElementSibling;
    if (!h || !h.classList.contains('chead')) {
      h = document.createElement('div');
      h.className = 'chead';
      el.before(h);
    }
    const hidden = state.hidden[id] || new Set();
    const key = (k) => (k.toggle === false
      ? `<span class="key" data-name="${esc(k.name)}">${swatch(k)}${esc(k.name)}</span>`
      : `<button type="button" class="key" data-chart="${id}" data-name="${esc(k.name)}" aria-pressed="${!hidden.has(k.name)}" title="${tr('toggleKey')}">${swatch(k)}${esc(k.name)}</button>`);
    h.innerHTML = `<div class="ct"><b>${esc(title)}</b>${note ? `<span>${note}</span>` : ''}</div>`
      + (keys.length ? `<div class="ck">${keys.map(key).join('')}</div>` : '');
  }
  const metric = (label, value, small = '') => `<div class="metric"><span>${esc(label)}</span><strong>${value}</strong><small>${small}</small></div>`;

  // ---------- panels ----------
  function renderRes() {
    const d = state.data.renewables;
    if (!d) return;
    const k = d.kpi || {};
    const tech = k.tech_error_mw || {};
    const g = d.gapfill || {};
    const estFlag = k.estimated ? `<span class="flag" title="${esc(tr('lagInfo'))}">${esc(gapWho(g))}</span>` : '';
    setSig('sigRes', {
      value: approx(k.estimated) + mw(k.res_error_mw),
      sub: `Solar <b>${sgn(tech.Solar)}</b> · On <b>${sgn(tech['Wind Onshore'])}</b> · Off <b>${sgn(tech['Wind Offshore'])}</b><br>${tr('vsId')}: <b>${sgn(k.res_error_id_mw)}</b> MW`,
      foot: `<span>${mtu(k.as_of)}</span>${estFlag}<span title="${tr('avg1hTitle')}">${tr('avg1h')} ${sgn(k.res_error_1h_mw)} MW</span><span>${tr('avgDay')} ${sgn(k.day_avg_error_mw)} MW</span>${deltas(k.changes)}${keptFlag(d.kept?.filter((x) => x.part !== 'A69/A18'))}`,
    });
    const hasFwd = isNum(k.next4h_revision_avg_mw);
    const rv = d.revisions, step = (m) => `${revAt(rv, m)} <b>${sgn(avg(rv?.values?.RES?.[m]))}</b>`;
    setSig('sigRev', {
      value: hasFwd ? mw(k.next4h_revision_avg_mw) : '—',
      sub: hasFwd ? `${tr('revSince')} ${step(15)} · ${step(30)} · ${step(60)}<br>${tr('restOfDay')} <b>${sgn(k.rest_of_day_revision_avg_mw)}</b> MW` : revText(rv),
      foot: `${hasFwd ? `<span>${hhmm(k.next4h_window_start)}–${hhmm(k.next4h_window_end)}</span>` : ''}<span>${tr('latestMinusDa')}</span>${keptFlag(d.kept?.filter((x) => x.part === 'A69/A18'))}`,
    });

    const s = d.series || {};
    const T = state.resTech;
    const pts = (suffix) => s[`${T} ${suffix}`] || [];
    const fill = pts('Actual Fill');
    const errOfficial = T === 'RES' ? s['RES Forecast Error'] : diff(pts('Actual'), pts('Day-ahead'));
    const errFill = T === 'RES' ? (s['RES Forecast Error Fill'] || []) : diff(fill, pts('Day-ahead'));
    const err = [...(errOfficial || []), ...errFill];
    const C = ['--s1', '--s2', '--s3', '--s4'].map(cssVar);
    const series = [[tr('actual'), 'Actual', 'solid'], [tr('dayAhead'), 'Day-ahead', 'dash'], [tr('idFc'), 'Intraday', 'dot'], [tr('latest'), 'Current', 'dashdot']];
    const main = series.map(([name, key, dash], i) => line(pts(key), name, C[i], dash));
    const keys = series.map(([name, , dash], i) => lk(name, C[i], dash));
    if (fill.length) {
      main.splice(1, 0, fillLine(pts('Actual'), fill, tr('actualPrelim'), C[0]));
      keys.splice(1, 0, lk(tr('actualPrelim'), C[0], 'dot'));
    }
    const dev = bars(err, 'y', 'MW', [tr('aboveFc'), tr('belowFc')], errFill.length ? new Set(errFill.map((q) => q.t)) : null);
    const range = xRange(main, dev);
    const techName = { RES: tr('techRES'), Solar: 'Solar', 'Wind Onshore': 'Wind onshore', 'Wind Offshore': 'Wind offshore' }[T] || T;
    head('chRes', techName, 'MW', keys);
    plot('chRes', main, baseLayout(), { xLabels: false, range });
    head('chResDiff', tr('resDevTitle'), 'MW', [bk(tr('aboveFc'), cssVar('--pos')), bk(tr('belowFc'), cssVar('--neg')),
      ...(errFill.length ? [bk(tr('prelim'), cssVar('--muted'), 0.35)] : [])]);
    plot('chResDiff', dev, baseLayout({ bargap: 0.15, shapes: prelimBand(errFill) }), { range });
    renderRev(rv);
    $('srcRes').innerHTML = gapChip(g);
  }

  // Latest forecast against its earlier states and day-ahead, per quarter hour.
  // One colour scale for all rows and technologies: the same MW has the same
  // colour. Square root, so that 50 MW is still visible next to 3 GW.
  const REV_FULL_MW = 3000;
  const avg = (list) => { const v = (list || []).filter(isNum); return v.length ? v.reduce((a, x) => a + x, 0) / v.length : null; };
  // Start of the quarter hour whose forecast is compared, e.g. 12:15.
  const revAt = (rv, m) => hhmm(new Date(Date.parse(rv.as_of) - m * 60e3).toISOString());
  const revText = (rv) => tr(!isLive() ? 'revToday' : rv && !rv.times.length ? 'revOver' : 'revNone');
  function renderRev(rv) {
    const el = $('revHeat'), rows = rv?.values?.[state.resTech];
    const open = isLive() && !!rows;
    el.hidden = !open;
    if (!open) { el.innerHTML = ''; head('revHeat', '', '', []); el.previousElementSibling.replaceChildren(); return; }
    const end = (t) => new Date(Date.parse(t) + 900e3).toISOString(), n = rv.times.length;
    head('revHeat', tr('revTitle'), n ? `MW · ${hhmm(rv.times[0])}–${hhmm(end(rv.times[n - 1]))}` : '', [bk(tr('revMore'), cssVar('--pos')), bk(tr('revLess'), cssVar('--neg'))]);
    if (!rv.newer || !n) { el.innerHTML = `<div class="empty">${revText(rv)}</div>`; return; }
    const names = { ...Object.fromEntries([15, 30, 60].map((m) => [m, tr('asOf', { t: revAt(rv, m) })])), da: tr('dayAhead') };
    const cell = (v, i) => `<td data-i="${i}" class="${v > 0 ? 'more' : v < 0 ? 'less' : ''}" style="--x:${Math.min(1, Math.sqrt(Math.abs(v || 0) / REV_FULL_MW)).toFixed(2)}" aria-label="${isNum(v) ? `${sgn(v)} MW` : '—'}"></td>`;
    el.innerHTML = `<table><tbody>${['15', '30', '60', 'da'].map((m) => {
      const from = m === 'da' || !rv.since ? 0 : Date.parse(rv.since) + m * 60e3;
      const cells = rows[m].some(isNum) || from <= Date.now() ? rows[m].map(cell).join('') : `<td class="wait" colspan="${n}">${tr('revFrom', { t: hhmm(new Date(from).toISOString()) })}</td>`;
      return `<tr><th scope="row">${names[m]}</th>${cells}<td class="mean">${sgn(avg(rows[m]))}</td></tr>`;
    }).join('')}</tbody><tfoot><tr><th></th>${rv.times.map((t) => `<td>${hhmm(t).endsWith(':00') ? `<span>${hhmm(t)}</span>` : ''}</td>`).join('')}<td class="mean">Ø</td></tr></tfoot></table>`;
    // One quarter hour at a time, like in the charts: mouse over it or tap it.
    const show = (ev) => {
      const td = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('#revHeat td[data-i]');
      el.querySelector('.mtu-tip')?.remove();
      if (!td) return;
      const i = Number(td.dataset.i), tip = Object.assign(document.createElement('div'), { className: 'mtu-tip' });
      tip.innerHTML = `<b>${hhmm(rv.times[i])}–${hhmm(end(rv.times[i]))}</b>` + Object.keys(rows).map((m) =>
        `<span class="sw"></span><span>${names[m]}</span><span class="v">${isNum(rows[m][i]) ? `${sgn(rows[m][i])} MW` : '—'}</span>`).join('');
      el.append(tip);
      const x = td.offsetLeft + td.offsetWidth / 2 - tip.offsetWidth / 2;
      Object.assign(tip.style, { left: `${Math.max(0, Math.min(x, el.clientWidth - tip.offsetWidth))}px`, top: `${-tip.offsetHeight - 4}px` });
    };
    el.onpointermove = show;
    el.onpointerdown = show;
    // a finger leaves right after the tap: keep the box until the next touch elsewhere
    el.onpointerleave = (ev) => { if (ev.pointerType === 'mouse') el.querySelector('.mtu-tip')?.remove(); };
  }
  document.addEventListener('pointerdown', (ev) => { if (!ev.target.closest?.('#revHeat')) document.querySelector('#revHeat .mtu-tip')?.remove(); });

  function renderLoad() {
    const d = state.data.load;
    if (!d) return;
    const k = d.kpi || {}, s = d.series || {};
    const g = d.gapfill || {};
    const estFlag = k.estimated ? `<span class="flag" title="${esc(tr('lagInfo'))}">${esc(gapWho(g))}</span>` : '';
    setSig('sigResid', {
      value: approx(k.estimated) + mw(k.residual_surprise_mw),
      sub: `${tr('residualLoad')} <b>${fmt(k.residual_load_mw)}</b> MW<br>${tr('loadActMinusDa')} <b>${sgn(k.load_error_mw)}</b> MW`,
      foot: `<span>${mtu(k.surprise_as_of)}</span>${estFlag}<span>${tr('avg1h')} ${sgn(k.residual_surprise_1h_mw)} MW</span><span>${tr('avgDay')} ${sgn(k.day_avg_surprise_mw)} MW</span>${keptFlag(d.kept)}`,
    });
    // Colour = quantity (Last / Residuallast), dash = Ist / Day-Ahead.
    const cL = cssVar('--s1'), cR = cssVar('--s3');
    const keys = [lk(tr('loadAct'), cL), lk(tr('loadDa'), cL, 'dash'), lk(tr('residAct'), cR), lk(tr('residDa'), cR, 'dash')];
    const main = [s['Load Actual'], s['Load Forecast'], s['Residual Load Actual'], s['Residual Load Forecast']]
      .map((pts, i) => line(pts, keys[i].name, keys[i].color, keys[i].dash));
    // v5.9: bridged MTUs as dotted continuations, lighter bars.
    const loadFill = s['Load Actual Fill'] || [], residFill = s['Residual Load Actual Fill'] || [], surpFill = s['Residual Load Surprise Fill'] || [];
    [[loadFill, s['Load Actual'], tr('loadActPrelim'), cL], [residFill, s['Residual Load Actual'], tr('residActPrelim'), cR]].forEach(([fill, official, name, color]) => {
      if (!fill.length) return;
      main.push(fillLine(official, fill, name, color));
      keys.push(lk(name, color, 'dot'));
    });
    const dev = bars([...(s['Residual Load Surprise'] || []), ...surpFill], 'y', 'MW', [tr('higherFc'), tr('lowerFc')],
      surpFill.length ? new Set(surpFill.map((q) => q.t)) : null);
    const range = xRange(main, dev);
    head('chLoad', tr('loadTitle'), 'MW', keys);
    plot('chLoad', main, baseLayout(), { xLabels: false, range });
    head('chLoadDiff', tr('residDevTitle'), 'MW', [bk(tr('higherFc'), cssVar('--pos')), bk(tr('lowerFc'), cssVar('--neg')),
      ...(surpFill.length ? [bk(tr('prelim'), cssVar('--muted'), 0.35)] : [])]);
    plot('chLoadDiff', dev, baseLayout({ bargap: 0.15, shapes: prelimBand(surpFill) }), { range });
    const la = ys([...(s['Load Actual'] || []), ...loadFill]);
    $('srcLoad').innerHTML = gapChip(g);
    $('mLoad').innerHTML = [
      metric(tr('residNow'), `${k.estimated ? '≈ ' : ''}${fmt(k.residual_load_mw)} MW`, k.estimated ? `${hhmm(k.as_of)} · ${tr('prelim')}` : hhmm(k.as_of)),
      metric(tr('loadFcErr'), `${sgn(k.load_error_mw)} MW`, tr('loadActMinusDaLong')),
      metric(tr('meanErr'), `${sgn(k.day_avg_surprise_mw)} MW`, tr('residSince0')),
      metric(tr('peakLoad'), `${fmt(la.length ? Math.max(...la) : null)} MW`, tr('since0')),
    ].join('');
  }

  function renderFlow() {
    const d = state.data.borders;
    if (!d) return;
    const k = d.kpi || {}, s = d.series || {}, cov = d.coverage || {};
    const flags = d.flags || [];
    const lagB = Object.keys(d.freshness?.lagging_borders || {}).map((b) => BORDER_NAMES[b] || b);
    setSig('sigFlow', {
      value: mw(k.net_import_mw),
      sub: `Intraday <b>${sgn(k.intraday_xb_mw)}</b> · ${tr('physMinusSched')} <b>${sgn(k.unscheduled_mw)}</b><br>${tr('daSched')} <b>${sgn(k.da_schedule_mw)}</b> MW`,
      foot: `<span>${mtu(k.as_of)}</span><span>${tr('bordersN', { n: cov.physical_series ?? 0, m: cov.expected ?? 0 })}</span>${lagB.length && d.freshness?.stale ? `<span class="flag" title="${esc(tr('bordersLag', { b: lagB.join(', ') }))}">⚠ ${esc(lagB.join(', '))}</span>` : ''}${flags.length ? `<span class="flag">⚠ ${flags.map((f) => BORDER_NAMES[f.border] || f.border).join(', ')} 0 MW</span>` : ''}${keptFlag(d.kept)}`,
      tag: null,
    });
    const sel = $('flowBorder');
    if (sel.options.length <= 1) {
      (k.selected_borders || []).forEach((b) => sel.add(new Option(BORDER_NAMES[b] || b, b)));
    }
    const b = sel.value;
    const src = b === 'TOTAL'
      ? { p: s['Net Physical Import'], da: s['Net DA Schedule'], tot: s['Net Total Schedule'] }
      : { p: d.borders?.[b]?.physical, da: d.borders?.[b]?.scheduled, tot: d.borders?.[b]?.total };
    const keys = [lk(tr('physical'), cssVar('--s1')), lk(tr('daSchedule'), cssVar('--s2'), 'dash'), lk(tr('totalSchedule'), cssVar('--s3'), 'dot')];
    head('chFlow', b === 'TOTAL' ? tr('netImportAll') : tr('border', { b: BORDER_NAMES[b] || b }), tr('flowNote'), keys);
    plot('chFlow', [src.p, src.da, src.tot].map((pts, i) => line(pts, keys[i].name, keys[i].color, keys[i].dash)), baseLayout());

    const rows = (d.table || []).slice().sort((a, c) => Math.abs(c.physical ?? 0) - Math.abs(a.physical ?? 0));
    const flagText = { zero_flow_all_day: tr('flag0All'), zero_physical_with_schedule: tr('flag0Phys') };
    $('tFlow').innerHTML = `<thead><tr><th>${tr('thBorder')}</th><th class="num">${tr('physical')}</th><th class="num">${tr('dayAhead')}</th><th class="num">${tr('thTotal')}</th><th class="num">Intraday</th><th class="num" title="${tr('physSchedTitle')}">${tr('physMinusSched')}</th><th>${tr('thNote')}</th></tr></thead><tbody>` +
      rows.map((r) => `<tr><td>${esc(BORDER_NAMES[r.border] || r.border)}</td><td class="num">${sgn(r.physical)}</td><td class="num">${sgn(r.scheduled)}</td><td class="num">${sgn(r.total)}</td><td class="num">${sgn(r.intraday)}</td><td class="num">${sgn(r.unscheduled)}</td><td>${r.flag ? `<span class="flag">⚠ ${esc(flagText[r.flag] || r.flag)}</span>` : ''}</td></tr>`).join('') +
      `<tr><td><b>${tr('total')}</b></td><td class="num"><b>${sgn(k.net_import_mw)}</b></td><td class="num"><b>${sgn(k.da_schedule_mw)}</b></td><td class="num"><b>${sgn(k.total_schedule_mw)}</b></td><td class="num"><b>${sgn(k.intraday_xb_mw)}</b></td><td class="num"><b>${sgn(k.unscheduled_mw)}</b></td><td class="muted">MTU ${hhmm(k.as_of)}</td></tr></tbody>`;
    // Chips only for gaps; the full coverage sits under "Quellen & Methodik".
    const covItems = [[tr('physical'), cov.physical_series, cov.physical_total_complete], [tr('daSchedule'), cov.scheduled_series, cov.scheduled_total_complete],
      [tr('totalSched'), cov.total_series, cov.total_schedule_complete]];
    const covText = ([name, n]) => tr('covOf', { name, n: n ?? 0, m: cov.expected ?? 0 });
    $('srcFlow').innerHTML = covItems.filter(([, , ok]) => !ok).map((c) => chip(covText(c), 'warn')).join('');
    $('srcFlowAll').textContent = covItems.map((c) => `${c[2] ? '✓' : '!'} ${covText(c)}`).join(' · ');
  }

  function renderOut() {
    const d = state.data.outages;
    if (!d) return;
    const k = d.kpi || {}, zones = d.zones || {};
    const de = zones.DE_LU || {};
    setSig('sigOut', {
      value: mw(de.unavailable_mw, false),
      sub: `${tr('ofWhichUnplanned')} <b>${fmt(de.forced_mw)}</b> MW<br>Δ 24 h <b>${sgn(de.delta_24h_mw)}</b> · ${tr('unplannedDelta')} <b>${sgn(de.forced_delta_24h_mw)}</b>`,
      foot: `<span id="outAsOf">${tr('asOf', { t: hhmm(checkedAt('outages', k.as_of)) })}</span><span>${tr('newChanged', { n: k.recent_notices ?? 0, m: k.recent_forced_notices ?? 0 })}</span>${de.complete === false ? `<span class="flag">${tr('incompleteFlag')}</span>` : ''}${keptFlag(d.kept)}`,
    });
    const zoneOrder = ['DE_LU', 'FR', 'NL', 'BE'];
    $('tZones').innerHTML = `<thead><tr><th>Zone</th><th class="num">${tr('thUnavail')}</th><th class="num">${tr('thUnplanned')}</th><th class="num">${tr('thPlanned')}</th><th class="num">Δ 24 h</th><th class="num">${tr('thUnplDelta')}</th><th class="num">${tr('thActive')}</th><th>${tr('thData')}</th></tr></thead><tbody>` +
      zoneOrder.map((z) => {
        const r = zones[z] || {};
        const what = r.source ? (String(r.source).includes('A77') ? tr('unitPlant') : tr('unitOnly'))
          + (r.a77_plant_only_units ? tr('plantsWithout', { n: r.a77_plant_only_units }) : '') : '';
        const src = !r.source ? `<span class="flag">${tr('noDataFlag')}</span>`
          : r.complete === false ? `<span class="flag" title="${esc(what)}">${tr('incompleteFlag')}</span>` : `<span class="muted" title="${esc(what)}">${tr('complete')}</span>`;
        return `<tr><td><b>${ZONE_NAMES[z]}</b></td><td class="num">${fmt(r.unavailable_mw)}</td><td class="num">${fmt(r.forced_mw)}</td><td class="num">${fmt(r.planned_mw)}</td><td class="num">${sgn(r.delta_24h_mw)}</td><td class="num">${sgn(r.forced_delta_24h_mw)}</td><td class="num">${fmt(r.active_events)}</td><td>${src}</td></tr>`;
      }).join('') + '</tbody>';

    // All zones in one chart, like the table above. Fixed categorical order
    // (validated: adjacent pairs pass CVD/normal-vision in both themes);
    // direct labels at the line ends are the second channel besides colour.
    const zoneColors = { DE_LU: cssVar('--s1'), FR: cssVar('--s2'), NL: cssVar('--s3'), BE: cssVar('--s4') };
    const outTraces = OUT_ZONES.map((zn) => line(d.series?.[zn], ZONE_NAMES[zn], zoneColors[zn]));
    const hiddenZones = state.hidden.chOut || new Set();
    // Labels start where the line ends: after the step of its last MTU.
    const ends = OUT_ZONES.filter((zn) => !hiddenZones.has(ZONE_NAMES[zn]))
      .map((zn) => ({ zn, p: (d.series?.[zn] || []).at(-1), step: outTraces[OUT_ZONES.indexOf(zn)].meta.step }))
      .filter((e) => e.p && isNum(e.p.v));
    const top = Math.max(1, ...ends.map((e) => e.p.v));
    const minGap = top * 0.09;  // keep end labels apart when zones sit close (e.g. NL/BE)
    const placed = ends.sort((a, b) => a.p.v - b.p.v).map((e) => ({ ...e, y: e.p.v }));
    placed.forEach((e, i) => { if (i && e.y - placed[i - 1].y < minGap) e.y = placed[i - 1].y + minGap; });
    const labels = placed.map((e) => ({
      x: utcX(Date.parse(e.p.t) + e.step), y: e.y, xref: 'x', yref: 'y', xanchor: 'left', xshift: 6, showarrow: false,
      text: `<span style="color:${zoneColors[e.zn]}">■</span> ${ZONE_NAMES[e.zn]}`, font: { size: 11, color: cssVar('--text-2') },
    }));
    head('chOut', tr('outTitle'), 'MW', OUT_ZONES.map((zn) => lk(ZONE_NAMES[zn], zoneColors[zn])));
    // Fixed time range: with autorange Plotly widens the axis until the end
    // labels fit inside the plot, on a phone by half a day. The labels sit at
    // the range end and extend into the right margin instead.
    plot('chOut', outTraces, baseLayout({
      margin: { l: 56, r: 64, t: 12, b: 30 }, annotations: labels,
      yaxis: Object.assign(baseLayout().yaxis, { rangemode: 'tozero' }),
    }), { range: xRange(outTraces) });

    const typeLabel = (n) => (n.notice_type === 'forced' ? `<span class="flag">${tr('unplanned')}</span>` : n.notice_type === 'planned' ? tr('planned') : tr('unknown'));
    const window_ = (n) => `${dayTime(n.event_start)} – ${n.duration_class === 'open_ended' ? tr('open') : dayTime(n.event_end)}`;
    const recent = d.recent || [];
    $('tRecent').innerHTML = recent.length
      ? `<thead><tr><th>${tr('thPublished')}</th><th>Zone</th><th>${tr('thPlant')}</th><th>${tr('thFuel')}</th><th class="num">MW</th><th>${tr('thType')}</th><th>${tr('thPeriod')}</th><th>Status</th></tr></thead><tbody>` +
        recent.map((n) => `<tr><td>${dayTime(n.published)}${n.revision > 1 ? ` <span class="muted">Rev. ${n.revision}</span>` : ''}</td><td>${ZONE_NAMES[n.zone] || esc(n.zone)}</td><td>${esc(n.plant)}</td><td>${fuel(n.fuel)}</td><td class="num">${fmt(n.unavailable_mw)}</td><td>${typeLabel(n)}</td><td>${window_(n)}</td><td>${noticeState(n)}</td></tr>`).join('') + '</tbody>'
      : `<tbody><tr><td class="muted">${tr('noRecent')}</td></tr></tbody>`;
    renderNotices();
    // Chips only for problems; the full status sits under "Quellen & Methodik".
    const st = Object.entries(d.source_status || {}).flatMap(([zone, docs]) => Object.entries(docs).map(([doc, v]) => ({ zone, doc, v })));
    // ENTSO-E's "No matching data" for a notice type means: no notices of
    // that type in the window. The backend counts that as complete.
    const none = (v) => v === 'no_data' || v === 'empty';
    const cls = (v) => (none(v) ? 'ok' : stateCls(v));
    const stText = (e) => `${ZONE_NAMES[e.zone] || e.zone} ${DOCS[lang()][e.doc] || e.doc}: ${none(e.v) ? tr('noNotices') : stateName(e.v)}`;
    $('srcOut').innerHTML = st.filter((e) => cls(e.v) !== 'ok').map((e) => chip(stText(e), cls(e.v))).join('');
    $('srcOutAll').textContent = st.map((e) => `${cls(e.v) === 'ok' ? '✓' : '!'} ${stText(e)}`).join(' · ');
  }

  const noticeState = (n) => (n.state === 'active' ? tr('active') : n.state === 'upcoming' ? tr('upcoming') : tr('ended'));
  function renderNotices() {
    const d = state.data.outages;
    if (!d) return;
    const fz = $('fZone').value, ft = $('fType').value, fs = $('fState').value, q = $('fText').value.trim().toLowerCase();
    const rows = (d.notices || []).filter((n) => (!fz || n.zone === fz) && (!ft || n.notice_type === ft) && (!fs || n.state === fs)
      && (!q || `${n.plant} ${n.fuel} ${FUEL_DE[n.fuel] || ''} ${n.reason_text || ''}`.toLowerCase().includes(q)));
    $('fCount').textContent = tr('countNotices', { n: rows.length, m: (d.notices || []).length });
    const durLabel = { bounded: tr('lt30'), long_term: tr('ge30'), open_ended: tr('open'), unknown: '?' };
    $('tNotices').innerHTML = `<thead><tr><th>Status</th><th>Zone</th><th>${tr('thPlant')}</th><th>${tr('thFuel')}</th><th class="num">MW</th><th class="num">${tr('thNominal')}</th><th>${tr('thType')}</th><th>${tr('thDuration')}</th><th>${tr('thPeriod')}</th><th>${tr('thPublished')}</th><th>${tr('thReason')}</th></tr></thead><tbody>` +
      rows.slice(0, 500).map((n) => `<tr><td>${noticeState(n)}</td><td>${ZONE_NAMES[n.zone] || esc(n.zone)}</td><td>${esc(n.plant)}</td><td>${fuel(n.fuel)}</td><td class="num">${fmt(n.unavailable_mw)}</td><td class="num">${fmt(n.nominal_mw)}</td><td>${n.notice_type === 'forced' ? `<span class="flag">${tr('unplanned')}</span>` : n.notice_type === 'planned' ? tr('planned') : '?'}</td><td>${durLabel[n.duration_class] || ''}</td><td>${dayTime(n.event_start)} – ${n.duration_class === 'open_ended' ? tr('open') : dayTime(n.event_end)}</td><td>${dayTime(n.published)}</td><td class="wrapcell">${esc(n.reason_text || '')}</td></tr>`).join('') + '</tbody>';
  }

  // Display names for the balancing sources (API labels are technical).
  const SYS_SOURCES = {
    de: { A86: 'Bilanz (ENTSO-E A86)', A85: 'reBAP (ENTSO-E A85)', NTP: 'netztransparenz.de', '12.3.E': 'Regelenergie (ENTSO-E A24)', DA: 'Day-Ahead-Preise (ENTSO-E)',
          DA_EC: 'Day-Ahead-Preise von Energy-Charts/SMARD, ENTSO-E hat keine' },
    en: { A86: 'Balance (ENTSO-E A86)', A85: 'reBAP (ENTSO-E A85)', NTP: 'netztransparenz.de', '12.3.E': 'Balancing energy (ENTSO-E A24)', DA: 'Day-ahead prices (ENTSO-E)',
          DA_EC: 'Day-ahead prices from Energy-Charts/SMARD, ENTSO-E has none' },
  };
  function renderSys() {
    const d = state.data.balancing;
    if (!d) return;
    const k = d.kpi || {}, s = d.series || {}, src = d.sources || {};
    // netztransparenz (mode 'ntp'): system balance = −NRV-Saldo, reBAP =
    // AEP-Schätzer until settled. Without it the ENTSO-E fallback: A86 (×4),
    // extended by −NRV-Saldo where available, and A85.
    const ntpMode = d.mode === 'ntp';
    const lede = $('pSys').querySelector('.panel-head p');
    lede.dataset.ntp ||= lede.innerHTML;
    const ledeHtml = ntpMode ? lede.dataset.ntp : TXT.sysLedeEntsoe.map((t, i) => `<span data-lang="${i ? 'en' : 'de'}">${esc(t)}</span>`).join('');
    if (lede.innerHTML !== ledeHtml) lede.innerHTML = ledeHtml;
    const nowState = k.system_now_state || k.imbalance_state;
    const short = nowState === 'deficit', long = nowState === 'surplus';
    const stateText = short ? tr('sysShort') : long ? tr('sysLong') : nowState === 'balanced' ? tr('balanced') : '—';
    const fromNrv = (k.system_now_source || '').startsWith('NRV');
    const single = k.price_mode === 'single' || !(s['Imbalance price long'] || []).length;
    const price = k.price_mode === 'single' ? k.imbalance_price_eur_mwh : k.imbalance_price_short_eur_mwh;
    // Same-day reBAP is an operational estimate; the settled price comes later.
    const prelim = k.price_status !== 'final';
    const deSeries = (s['aFRR net DE'] || []).length > 0;
    const afrrNow = isNum(k.afrr_de_mw) ? k.afrr_de_mw : k.afrr_partial_mw;
    const mfrrNow = isNum(k.mfrr_de_mw) ? k.mfrr_de_mw : k.mfrr_partial_mw;
    const missing = (k.afrr_missing_areas || []).join(', ');
    const act = isNum(afrrNow) ? `aFRR <b>${sgn(afrrNow)}</b> MW${isNum(k.afrr_de_mw) ? '' : ` <span class="muted">(${tr('excl')} ${esc(missing)})</span>`}` : 'aFRR —';
    const officialMw = isNum(k.imbalance_volume_mwh) ? k.imbalance_volume_mwh * 4 : null;
    // Status of the balance figures: operational until settled (netztransparenz).
    const balStatus = k.imbalance_status === 'final' ? tr('settled') : k.imbalance_status === 'mixed' ? tr('partlySettled') : tr('operational');
    const balTitle = k.imbalance_status === 'final' ? tr('settledTitle') : tr('operationalTitle');
    setSig('sigSys', ntpMode ? {
      value: isNum(k.system_now_mw) ? `${sgn(k.system_now_mw)}<small>MW</small>` : '—',
      sub: `${stateText} · ${prelim ? tr('rebapPrel') : 'reBAP'} <b>${fmt(price, NF2)}</b> €/MWh<br>${act} · mFRR <b>${sgn(mfrrNow)}</b> MW`,
      foot: `<span>${mtu(k.system_now_as_of)}</span><span title="${balTitle}">${balStatus}</span><span>${tr('avg1h')} ${sgn(k.imbalance_1h_avg_mw)} MW</span>${deltas(k.system_now_changes)}`,
      tag: short ? { cls: 'bull', text: tr('tagShort') } : long ? { cls: 'bear', text: tr('tagLong') } : null,
    } : {
      value: isNum(k.system_now_mw) ? `${sgn(k.system_now_mw)}<small>MW</small>` : '—',
      sub: `${stateText} · ${prelim ? tr('rebapPrel') : 'reBAP'} <b>${fmt(price, NF2)}</b> €/MWh<br>${tr('officialAt', { t: hhmm(k.as_of) })}: <b>${sgn(officialMw)}</b> MW · ${act}`,
      foot: `<span>${mtu(k.system_now_as_of || k.as_of)}</span><span title="${fromNrv ? tr('fromNrvTitle') : tr('fromA86Title')}">${!fromNrv && k.imbalance_status === 'final' ? tr('final') : tr('prelim')}</span><span title="${k.imbalance_nowcast_points ? tr('h1Nowcast') : tr('h1A86')}">${tr('avg1h')} ${sgn(k.imbalance_1h_avg_mw)} MW${k.imbalance_nowcast_points ? '*' : ''}</span>${deltas(k.system_now_changes || k.changes)}`,
      tag: short ? { cls: 'bull', text: tr('tagShort') } : long ? { cls: 'bear', text: tr('tagLong') } : null,
    });

    // One quantity, one sign, one unit: system balance in MW (A86 MWh per
    // 15 min × 4), + = long. The latest quarter-hours come from the TSOs'
    // own figure on netztransparenz until the A86 sum is complete.
    const toMw = (pts) => (pts || []).map((q) => ({ t: q.t, v: isNum(q.v) ? q.v * 4 : q.v }));
    const nowcast = ntpMode ? [] : toMw(s['Net imbalance volume nowcast']);
    const prelimSet = new Set(nowcast.map((q) => q.t));
    const bal = ntpMode ? bars(s['System balance MW'], 'y', 'MW', [tr('tagLong'), tr('tagShort')])
      : bars([...toMw(s['Net imbalance volume']), ...nowcast], 'y', 'MW', [tr('tagLong'), tr('tagShort')], prelimSet);
    const euro = { hovertemplate: '%{y:,.2f} €/MWh' };
    const cP = cssVar('--s2'), cA = cssVar('--s3'), cM = cssVar('--s4'), cN = cssVar('--text-2'), cD = cssVar('--s1'), cX = cssVar('--s5');
    // Day-ahead price (DE-LU) as the reference: dashed, as Day-Ahead is everywhere on the desk.
    const daPts = s['Day-ahead price'] || [];
    const reKeys = single ? [lk('reBAP', cP)] : [lk(tr('priceLong'), cP), lk(tr('priceShort'), cM, 'dash')];
    const priceKeys = daPts.length ? [...reKeys, lk(tr('dayAhead'), cD, 'dash')] : single ? [] : reKeys;
    const priceTr = single ? [line(s['Imbalance price'], 'reBAP', cP, 'solid', 'y', euro)]
      : reKeys.map((k, i) => line(s[i ? 'Imbalance price short' : 'Imbalance price long'], k.name, k.color, k.dash, 'y', euro));
    if (daPts.length) priceTr.push(line(daPts, tr('dayAhead'), cD, 'dash', 'y', euro));
    // Regelenergie: need (NRV-Saldo) and what was activated in Germany (aFRR, mFRR); all three in
    // the German sign: + = Unterdeckung, hochregeln. The NRV line stays although the bars above show
    // −NRV: the gap is what came across borders (IGCC netting, PICASSO, MARI), 20.11.–03.12.2026 in
    // the median 79 % of the NRV-Saldo when |NRV| ≥ 300 MW, from 10 % to almost all of it.
    // "über Grenzen" shows that part directly: aFRR through PICASSO and IGCC plus mFRR through MARI,
    // net, + = import (netztransparenz SRL-/MRL-Optimierung). NRV - aFRR - mFRR - it leaves a median
    // 43 MW, 05.10.-04.12.2026 (without it 204 MW). Only with netztransparenz.
    const without = deSeries ? '' : ` (${tr('excl')} ${missing || '—'})`;
    const mfrrPts = (s['mFRR net DE'] || []).length ? s['mFRR net DE'] : s['mFRR net partial'];
    const xbPts = s['Across borders'] || [];
    let regKeys, reg;
    if (xbPts.length) {
      // Three lines: NRV-Saldo (need), Inland (aFRR + mFRR activated in Germany), über Grenzen
      // (aFRR via PICASSO/IGCC + mFRR via MARI). The hover splits each into aFRR and mFRR.
      // mFRR is zero in about 99 % of quarter-hours, so instead of two near-flat lines it
      // shows as a marker on top wherever it runs (in Germany or via MARI).
      const byT = (pts) => toMap((pts || []).filter((p) => isNum(p.v)));
      const aIn = byT(s['aFRR net DE']), mIn = byT(mfrrPts), aX = byT(s['aFRR across borders']), mX = byT(s['mFRR across borders']);
      const ts = (...maps) => [...new Set(maps.flatMap((mp) => [...mp.keys()]))].sort((u, v) => Date.parse(u) - Date.parse(v));
      const sum = (a, b) => ts(a, b).filter((t) => a.has(t)).map((t) => ({ t, v: a.get(t) + (b.get(t) || 0) }));
      const split = (a, b) => {
        const at = new Map([...a.keys()].map((t) => [Date.parse(t), t]));
        return (x) => {
          const t = at.get(Date.parse(`${x}Z`));
          if (!t) return '';
          const va = a.get(t), vb = b.get(t) || 0;
          return `${fmt(va + vb)} MW · aFRR ${fmt(va)} · mFRR ${fmt(vb)}`;
        };
      };
      const withSplit = (tr_, a, b) => Object.assign(tr_, { customdata: tr_.x.map(split(a, b)), hovertemplate: '%{customdata}' });
      regKeys = [lk(tr('nrv'), cN, 'dot'), lk(tr('domestic'), cA), lk(tr('xb'), cX)];
      reg = [line(s['NRV-Saldo'], regKeys[0].name, cN, 'dot'),
        withSplit(line(sum(aIn, mIn), regKeys[1].name, cA), aIn, mIn),
        withSplit(line(sum(aX, mX), regKeys[2].name, cX), aX, mX)];
      const runs = ts(mIn, mX).filter((t) => Math.abs(mIn.get(t) || 0) > 0.5 || Math.abs(mX.get(t) || 0) > 0.5);
      if (runs.length) {
        const vals = reg.flatMap((t) => t.y.filter(isNum)).concat(0);
        const hi = Math.max(...vals), lo = Math.min(...vals);
        const step = 15 * 60000;
        reg.push({ type: 'scatter', mode: 'markers', x: runs.map((t) => utcX(Date.parse(t) + step / 2)), y: runs.map(() => hi + (hi - lo) * 0.08),
          marker: { symbol: 'triangle-down', size: 9, color: cM }, cliponaxis: false, hoverinfo: 'skip', showlegend: false, meta: { decor: true } });
        regKeys.push({ name: tr('mfrrRuns'), color: cM, kind: 'tri', toggle: false });
      }
    } else {
      regKeys = [lk(tr('nrv'), cN, 'dot'), lk(`aFRR${without}`, cA), lk(`mFRR${without}`, cM)];
      reg = [s['NRV-Saldo'], deSeries ? s['aFRR net DE'] : s['aFRR net partial'], mfrrPts]
        .map((pts, i) => line(pts, regKeys[i].name, regKeys[i].color, regKeys[i].dash));
    }
    const range = xRange(bal, priceTr, reg);

    const shapes = [];
    if (nowcast.length) {
      // Preliminary quarter-hours: a quiet band behind the lighter bars.
      const x0 = Date.parse(nowcast[0].t), x1 = Date.parse(nowcast.at(-1).t) + bal[0].meta.step;
      shapes.push({ type: 'rect', layer: 'below', xref: 'x', yref: 'paper', x0: utcX(x0), x1: utcX(x1), y0: 0, y1: 1,
        fillcolor: cssVar('--line-soft'), opacity: 0.8, line: { width: 0 } });
    }
    head('chSys', tr('sysTitle'), tr(ntpMode ? 'sysNoteNtp' : 'sysNote'), [bk(tr('tagLong'), cssVar('--pos')), bk(tr('tagShort'), cssVar('--neg')),
      ...(nowcast.length ? [bk(tr('prelim'), cssVar('--muted'), 0.35)] : [])]);
    plot('chSys', bal, baseLayout({ shapes, bargap: 0.15 }), { xLabels: false, range });
    const priceNote = !ntpMode ? (prelim ? tr('priceEst') : '') : k.price_status === 'final' ? tr('priceSettled')
      : k.price_status === 'mixed' ? tr('priceMixed') : tr('priceEstNtp');
    const cut = priceAxis('chRebap', priceTr);
    const priceLayout = baseLayout();
    if (cut.range) priceLayout.yaxis = Object.assign({}, priceLayout.yaxis, { range: cut.range, autorange: false });
    head('chRebap', !single ? tr('priceDual') : daPts.length ? tr('pricesTitle') : 'reBAP', `€/MWh${priceNote}${cut.note}`, priceKeys);
    plot('chRebap', [...priceTr, ...cut.marks], priceLayout, { xLabels: false, range });
    head('chReg', tr('regTitle'), tr('regNote'), regKeys.filter((k, i) => (reg[i].x || []).length));
    plot('chReg', reg, baseLayout(), { range });

    const stateShort = short ? tr('tagShort') : long ? tr('tagLong') : nowState === 'balanced' ? tr('balanced') : '—';
    $('mSys').innerHTML = [
      metric(tr('sysNow'), isNum(k.system_now_mw) ? `${sgn(k.system_now_mw)} MW` : '—',
        `${stateShort} · ${hhmm(k.system_now_as_of || k.as_of)} · ${ntpMode ? balStatus : !fromNrv && k.imbalance_status === 'final' ? tr('final') : tr('prelim')}`),
      metric(tr('rebapNow'), `${fmt(price, NF2)} €/MWh`, `${hhmm(k.price_as_of)} · ${prelim ? tr('estimate') : tr('final')}`),
      // Same quarter-hour as the reBAP, so the difference compares like with like.
      ...(daPts.length ? [metric(tr('dayAhead'), `${fmt(k.da_price_eur_mwh, NF2)} €/MWh`, `reBAP − DA ${sgn(k.rebap_minus_da_eur_mwh, NF2)}`)] : []),
      metric(tr('rebapToday'), `${fmt(k.day_avg_price_eur_mwh)} / ${fmt(k.day_max_price_eur_mwh)} / ${fmt(k.day_min_price_eur_mwh)}`, tr('avgMaxMin')),
      metric(tr('regNow'), isNum(afrrNow) ? `aFRR ${sgn(afrrNow)} MW` : '—',
        `mFRR ${sgn(mfrrNow)} MW${isNum(k.afrr_de_mw) ? '' : ` · ${tr('excl')} ${esc(missing)}`}`),
    ].join('');
    $('mSys').classList.toggle('m5', daPts.length > 0);
    // Only problems are shown; the full status sits under "Quellen & Methodik".
    // With netztransparenz active, ENTSO-E A24 is just the fallback.
    const ntpOk = src.NTP?.state === 'ok';
    const relevant = Object.entries(src).filter(([key]) => !(ntpOk && key === '12.3.E'));
    const label = (key, v) => `${SYS_SOURCES[lang()][key] || v.label}${v.state === 'fallback' ? '' : `: ${stateName(v.state)}`}`;
    $('srcSys').innerHTML = relevant.filter(([, v]) => stateCls(v.state) !== 'ok').map(([key, v]) => chip(label(key, v), stateCls(v.state), v.scope || '')).join('');
    $('srcSysAll').textContent = relevant.map(([key, v]) => `${stateCls(v.state) === 'ok' ? '✓' : '!'} ${label(key, v)}`).join(' · ');
  }

  const RENDER = { renewables: renderRes, load: renderLoad, borders: renderFlow, outages: renderOut, balancing: renderSys };
  const CHART_OWNER = { chRes: 'renewables', chResDiff: 'renewables', chLoad: 'load', chLoadDiff: 'load', chFlow: 'borders',
    chOut: 'outages', chSys: 'balancing', chRebap: 'balancing', chReg: 'balancing' };

  // ---------- data loading ----------
  async function getJSON(url, ms = 150000, signal = null) {
    const ctl = new AbortController();
    const to = setTimeout(() => ctl.abort(), ms);
    signal?.addEventListener('abort', () => ctl.abort());
    try {
      const r = await fetch(url, { signal: ctl.signal, headers: { Accept: 'application/json' } });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
      return body;
    } finally { clearTimeout(to); }
  }

  const PANELS = Object.keys(RENDER);
  // How often tick() makes sure the watch loop runs (watch(): long poll, new data shows at once).
  const FRESHNESS_POLL_S = 15;

  // Live box in the system balance panel (today only): the minute NRV of the
  // last hour as bars with the sign of the system balance chart below (long
  // up, short down); minutes within ±500 MW are published only as "-" and
  // stay in the grey band. Below: the TSOs' NRV traffic light, the running and
  // the previous quarter-hour in counts, and how fresh the minutes are. The
  // server refreshes every 30 s; the page reloads it on /api/freshness.
  // The page waits on /api/nrv-live?after=<mark> (long poll): the server answers
  // as soon as it has a new minute or Ampel value, else 204 after 25 s. One
  // loop per page; it stops when the tab is hidden or another day is shown and
  // restarts on return (catchUp) or the next full load.
  async function loadLive() {
    if (!isLive()) { state.live = null; renderLive(); return; }
    if (state.liveLoop) return;
    state.liveLoop = true;
    try {
      while (isLive() && document.visibilityState === 'visible') {
        const mark = state.live?.mark;
        const t0 = Date.now();
        let r = null;
        try {
          const ctl = new AbortController(), to = setTimeout(() => ctl.abort(), 40000);
          r = await fetch(`/api/nrv-live${mark ? `?after=${encodeURIComponent(mark)}` : ''}`, { signal: ctl.signal, headers: { Accept: 'application/json' } })
            .finally(() => clearTimeout(to));
        } catch (_) { r = null; }
        if (r && r.status === 200) {
          const body = await r.json().catch(() => null);
          if (body && isLive()) { state.live = body; renderLive(); }
        } else if (!r || r.status !== 204 || Date.now() - t0 < 5000) {
          // error, or a server that does not wait (no background refresher): pause instead of spinning
          await new Promise((res) => setTimeout(res, 15000));
        }
      }
    } finally { state.liveLoop = false; }
    if (!isLive()) { state.live = null; renderLive(); }
  }
  const AMPEL_COLORS = { blue: '#4f86c6', green: '#3f9c5a', yellow: '#d8a520', red: '#d64545' };
  function ampelKey(a) {
    if (!a) return `<span class="key ampel-key">${tr('ampelNone')}</span>`;
    if (a.stale) return `<span class="key ampel-key">${tr('ampelStale', { s: hhmm(a.minute_end) })}</span>`;
    const c = `${tr(`ampel_${a.level}`)}${a.side ? `, ${tr(a.side === 'short' ? 'tagShort' : 'tagLong')}` : ''}`;
    const since = tr(a.since_open ? 'ampelSinceOpen' : 'ampelSince', { t: hhmm(a.since) });
    return `<span class="key ampel-key" title="${esc(tr('ampelTip', { s: hhmm(a.minute_end) }))}"><i style="background:${AMPEL_COLORS[a.level]}"></i>${esc(tr('ampelKey', { c, since }))}</span>`;
  }
  function renderLive() {
    const box = $('liveSys'), L = state.live, el = $('chLive');
    if (!box) return;
    if (!L || !isLive() || L.status === 'disabled' || L.date !== todayBerlin()) {
      box.hidden = true;
      if (window.Plotly && el.data) Plotly.purge(el);
      return;
    }
    box.hidden = false;
    state.liveDrawn = Date.now();
    const warn = cssVar('--warn');
    const keys = [bk(tr('tagLong'), cssVar('--pos')), bk(tr('tagShort'), cssVar('--neg')), bk(tr('keyDead'), cssVar('--mid'))];
    if (L.missing) keys.push(bk(tr('keyMissing'), warn));
    head('chLive', tr('liveTitle'), tr('liveNote'), keys);
    let ck = el.previousElementSibling.querySelector('.ck');
    if (!ck) { ck = document.createElement('div'); ck.className = 'ck'; el.previousElementSibling.append(ck); }
    ck.insertAdjacentHTML('afterbegin', ampelKey(L.ampel));
    if (L.status !== 'ok') {
      if (window.Plotly && el.data) Plotly.purge(el);
      el.innerHTML = `<div class="empty">${tr(L.status === 'no_data' ? 'noData' : 'liveError')}</div>`;
      return;
    }
    if (el.querySelector('.empty')) el.innerHTML = '';
    const pos = cssVar('--pos'), neg = cssVar('--neg'), muted = cssVar('--muted');
    const M = 60000, cells = L.minutes;
    const vals = cells.filter((c) => c.v !== null);
    const R = Math.max(1000, Math.ceil((Math.max(0, ...vals.map((c) => Math.abs(c.v))) * 1.1) / 500) * 500);
    const top = R * 1.04;
    const only = (st) => cells.filter((c) => st.includes(c.state));
    // Not yet published: from the frontier up to the running minute, counted here so it keeps up between answers.
    const pending = [];
    for (let t = Date.parse(L.newest_minute_end); t < Date.now(); t += M) pending.push({ t: new Date(t).toISOString() });
    // One trace per kind, all bars filling their minute; overlay so no trace shifts another.
    const barsOf = (arr, y, base, marker, tip, slot = 0.85) => ({
      type: 'bar', x: arr.map((c) => utcX(c.t)), y: arr.map(y), base: base === null ? undefined : arr.map(base),
      offset: ((1 - slot) / 2) * M, width: slot * M, marker, customdata: arr.map(tip), hovertemplate: '%{customdata}<extra></extra>',
    });
    const sideOf = (c) => tr(c.state === 'short' ? 'tagShort' : 'tagLong');
    const span = (c) => `${hhmm(c.t)}–${hhmm(new Date(Date.parse(c.t) + M).toISOString())}`;   // a minute is an interval: 18:52–18:53
    const traces = [
      barsOf(vals, (c) => -c.v, null, { color: vals.map((c) => (c.v > 0 ? neg : pos)) }, (c) => `${span(c)} · ${sgn(-c.v)} MW (${sideOf(c)})`),
      // Minutes in the band: invisible bars that only carry the tooltip.
      barsOf(only(['deadband']), () => 1000, () => -500, { color: 'rgba(0,0,0,0)' }, (c) => tr('liveDeadTip', { t: span(c) })),
      // Not yet published, up to the running minute: hatched, edge to edge.
      barsOf(pending, () => 2 * top, () => -top,
        { color: 'rgba(0,0,0,0)', pattern: { shape: '/', fgcolor: muted, size: 6, solidity: 0.18 }, line: { width: 0 } },
        (c) => tr('livePendingTip', { t: span(c) }), 1),
      barsOf(only(['missing']), () => 2 * top, () => -top,
        { color: 'rgba(0,0,0,0)', pattern: { shape: 'x', fgcolor: warn, size: 6, solidity: 0.25 }, line: { width: 0 } },
        (c) => tr('liveMissingTip', { t: span(c) }), 1),
    ];
    const t0 = Date.parse(L.start), tn = Date.parse(L.newest_minute_end), now = Math.max(Date.now(), tn + M / 2);
    const ticks = [];
    for (let t = Math.ceil(t0 / (15 * M)) * 15 * M; t <= now; t += 15 * M) ticks.push(t);
    const delay = Math.max(0, Math.round((Date.now() - tn) / M));
    const base = baseLayout();
    const layout = baseLayout({
      margin: { l: 56, r: 12, t: 18, b: 22 },
      barmode: 'overlay', hovermode: 'closest',
      hoverlabel: { bgcolor: cssVar('--surface-2'), bordercolor: cssVar('--line'), font: { color: cssVar('--text'), size: 12 } },
      xaxis: Object.assign({}, base.xaxis, { range: [utcX(t0), utcX(now)], tickvals: ticks.map(utcX), ticktext: ticks.map((t) => hhmm(new Date(t).toISOString())), fixedrange: true }),
      yaxis: Object.assign({}, base.yaxis, { range: [-top, top], tickvals: R <= 1500 ? [-R, -500, 0, 500, R] : [-R, 0, R], zeroline: true }),
      shapes: [
        { type: 'rect', xref: 'paper', x0: 0, x1: 1, y0: -500, y1: 500, fillcolor: cssVar('--mid'), opacity: 1, line: { width: 0 }, layer: 'below' },
        { type: 'line', x0: utcX(tn), x1: utcX(tn), yref: 'paper', y0: 0, y1: 1.08, line: { color: cssVar('--text-2'), width: 1 } },
      ],
      annotations: [{ x: utcX(tn), xanchor: 'right', yref: 'paper', y: 1.08, yanchor: 'middle', showarrow: false,
        text: tr('liveFrontier', { t: hhmm(L.newest_minute_end), d: delay }), font: { size: 11, color: cssVar('--text-2') }, xshift: -4 }],
    });
    Plotly.react(el, traces, layout, PLOT_CFG);
  }

  const PANEL_BOXES = { renewables: ['sigRes', 'sigRev', 'pRes'], load: ['sigResid', 'pLoad'], borders: ['sigFlow', 'pFlow'], outages: ['sigOut', 'pOut'], balancing: ['sigSys', 'pSys'] };
  const pickedDay = () => $('day').value || todayBerlin();
  // Another day takes a while: what is still from the day before is dimmed.
  const markOtherDay = () => PANELS.forEach((n) => PANEL_BOXES[n].forEach((id) => $(id).classList.toggle('other-day', !!state.dayOf[n] && state.dayOf[n] !== pickedDay())));
  // One load at a time; a new one replaces a running one at once (the server
  // finishes what it has begun and keeps it, so going back there is quick).
  // Returns false when it was replaced.
  async function load(names) {
    state.loadCtl?.abort();
    const day = pickedDay(), ctl = state.loadCtl = new AbortController();
    const replaced = () => state.loadCtl !== ctl || pickedDay() !== day;
    state.loading = true;
    $('refresh').classList.add('spinning');
    markOtherDay();
    await Promise.all(names.map(async (name) => {
      try {
        const data = await getJSON(`/api/${name}?day=${encodeURIComponent(day)}`, 150000, ctl.signal);
        if (replaced()) return;
        state.data[name] = data;
        state.dayOf[name] = day;
        delete state.errors[name];
        RENDER[name]();
        markOtherDay();
      } catch (e) {
        if (!replaced()) state.errors[name] = e.message || String(e);
      }
    }));
    if (state.loadCtl !== ctl) return false;
    state.loading = false;
    $('refresh').classList.remove('spinning');
    return !replaced();
  }

  function updateStatus() {
    const failed = Object.keys(state.errors);
    const partial = PANELS.filter((n) => state.data[n]?.quality?.state === 'partial');
    // Last time the server checked any panel; per-tile "min alt" shows data age.
    const built = PANELS.map((n) => Date.parse(checkedAt(n, state.data[n]?.updated))).filter(Number.isFinite);
    if ($('outAsOf')) $('outAsOf').textContent = tr('asOf', { t: hhmm(checkedAt('outages', state.data.outages?.kpi?.as_of)) });
    const stamp = tr('asOf', { t: built.length ? hhmm(new Date(Math.max(...built)).toISOString()) : '—' });
    const names = (list) => list.map((n) => PANEL_NAMES[lang()][n] || n).join(', ');
    // v5.9: "complete" says the series exist, not that they are current.
    const stale = PANELS.filter((n) => state.data[n]?.freshness?.stale);
    const lagging = {};
    stale.forEach((n) => Object.entries(state.data[n]?.gapfill?.lagging || {}).forEach(([a, t]) => { if (!(a in lagging) || (t && t < lagging[a])) lagging[a] = t; }));
    const lagAreas = Object.keys(lagging);
    const staleText = () => {
      if (!lagAreas.length) return tr('staleIn', { p: names(stale) });
      const since = Object.values(lagging).filter(Boolean).sort()[0];
      return since ? tr('lagSince', { a: areaNames(lagAreas), t: hhmm(new Date(Date.parse(since) + 900e3).toISOString()) }) : tr('lagNone', { a: areaNames(lagAreas) });
    };
    const staleInfo = () => [tr('staleInfo', { n: state.data[stale[0]]?.freshness?.stale_after_min ?? 90 }), names(stale), lagAreas.length ? tr('lagInfo') : '',
      Object.keys(state.data.borders?.freshness?.lagging_borders || {}).length && stale.includes('borders')
        ? tr('bordersLag', { b: Object.keys(state.data.borders.freshness.lagging_borders).map((b) => BORDER_NAMES[b] || b).join(', ') }) : ''].filter(Boolean).join(' · ');
    // Stale first: "Kraftwerke unvollständig" is the normal state of the
    // outage panel and would otherwise hide a five-hour-old tile.
    const kept = keptTexts(PANELS.flatMap((n) => state.data[n]?.kept || []));
    const warnText = [stale.length ? staleText() : '', kept.length ? kept[0] + (kept.length > 1 ? ` +${kept.length - 1}` : '') : '', partial.length ? tr('incompleteIn', { p: names(partial) }) : ''].filter(Boolean).join(' · ');
    const warnInfo = [stale.length ? staleInfo() : '', kept.length ? `${kept.join(', ')}. ${tr('keptInfo')}` : '', partial.length ? tr('incompleteInfo') : ''].filter(Boolean).join(' · ');
    if (failed.length) setStatus('bad', stamp, tr('errorIn', { p: names(failed) }), `${names(failed)}: ${state.errors[failed[0]]}`);
    else if (stale.length || kept.length || partial.length) setStatus('warn', stamp, warnText, warnInfo);
    else setStatus('ok', stamp, '', tr('allComplete'));
  }

  async function loadAll() {
    clearTimeout(state.dayTimer);
    if (state.loading && state.loadingAll === pickedDay()) return;   // already on its way
    state.loadingAll = pickedDay();
    setStatus('warn', tr('loading'), '');
    loadLive();   // long-poll loop, runs on its own
    watch();      // so does this one
    if (!await load(PANELS)) return;
    state.loadingAll = null;
    arm();
    updateStatus();
  }

  // Re-download only the panels whose content changed on the server.
  async function applyFreshness(f) {
    state.background = !!f.background;
    state.mark = f.mark;
    if (f.date !== ($('day').value || todayBerlin())) return loadAll();
    state.checked = f.checked;
    const changed = PANELS.filter((n) => f.panels?.[n] && (f.panels[n] !== state.data[n]?.updated || state.errors[n]));
    if (changed.length) {
      state.loadingAll = null;
      if (!await load(changed)) return;
    }
    updateStatus();
  }

  // The page waits on /api/watch?after=<mark> (long poll): the server answers as
  // soon as a panel has new content, else after 25 s. One loop per page; it stops
  // while the tab is hidden, another day is shown or live is off, and tick()
  // starts it again. Without the server-side refresher tick() reloads everything instead.
  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
  async function watch() {
    if (state.watching) return;
    state.watching = true;
    try {
      while (state.background !== false && $('auto').checked && isLive() && document.visibilityState === 'visible') {
        while (state.loading) await sleep(250);
        // Back from the background (catchUp): ask without waiting for a change.
        const wait = state.mark && !state.resync;
        state.resync = false;
        const ctl = state.watchCtl = new AbortController(), to = setTimeout(() => ctl.abort(), 40000);
        try {
          const r = await fetch(`/api/watch${wait ? `?after=${encodeURIComponent(state.mark)}` : ''}`, { signal: ctl.signal, headers: { Accept: 'application/json' } });
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const f = await r.json();
          while (state.loading) await sleep(250);
          if (!isLive()) break;   // another day was picked while waiting
          await applyFreshness(f);
          await sleep(1000);
        } catch (_) {   // keep the current view and try again
          for (let i = 0; i < 20 && !state.resync; i += 1) await sleep(500);
        } finally { clearTimeout(to); }
      }
    } finally { state.watching = false; }
  }

  // Short line (dot + "Stand 14:38" + problem, if any); everything else in the
  // tooltip, so the header stays one row on small screens.
  function setStatus(cls, text, detail = '', info = '') {
    $('statusDot').className = 'dot ' + cls;
    $('statusText').textContent = text;
    $('statusDetail').textContent = detail ? `· ${detail}` : '';
    const live = isLive() && $('auto').checked && !state.loading;
    const next = live ? tr(state.background === false ? 'nextUpdate' : 'liveNext', { s: Math.max(0, state.countdown) }) : tr('liveOff');
    $('status').title = [info, next].filter(Boolean).join(' · ');
    state.lastStatus = [cls, text, detail, info];
  }
  const isLive = () => ($('day').value || todayBerlin()) === todayBerlin();

  // The next check is a point in time, not a number of ticks: browsers run
  // timers of a background tab only once a minute (phones not at all), so
  // counting ticks stretched a 30 s poll to about 6 minutes there.
  function arm() {
    const s = state.background === false ? REFRESH_S : FRESHNESS_POLL_S;
    state.due = Date.now() + s * 1000;
    state.countdown = s;
  }
  // A desk left open over midnight follows the new day, unless another day was picked.
  function rollOver() {
    const today = todayBerlin();
    if (!state.followToday || !$('auto').checked || $('day').value === today || state.loading) return false;
    $('day').value = today;
    $('day').max = new Date(Date.now() + 2 * 864e5).toLocaleDateString('sv-SE', { timeZone: 'Europe/Berlin' });
    state.zoom = {};
    loadAll();
    return true;
  }
  function tick() {
    refreshAges();
    if (state.live && Date.now() - (state.liveDrawn || 0) > 10000) renderLive();   // the "now" edge moves on its own
    if (rollOver()) return;
    if (!$('auto').checked || !isLive() || state.loading) return;
    state.countdown = Math.max(0, Math.ceil((state.due - Date.now()) / 1000));
    if (state.countdown <= 0) {
      arm();
      if (state.background === false) return loadAll();
      loadLive();   // both loops run on their own; start them again if they ended
      watch();
    } else if (state.lastStatus) setStatus(...state.lastStatus);
  }

  function segment(id, key, after) {
    $(id).addEventListener('click', (ev) => {
      const b = ev.target.closest('button[data-v]');
      if (!b) return;
      $(id).querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      state[key] = b.dataset.v;
      after();
    });
  }

  // ---------- theme ----------
  // Default follows the OS; a click stores an explicit choice per browser.
  // The inline script in <head> applies the stored choice before first paint.
  const THEME_KEY = 'dpd-theme';
  const systemTheme = () => (window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const storedTheme = () => { try { const t = localStorage.getItem(THEME_KEY); return t === 'light' || t === 'dark' ? t : null; } catch (_) { return null; } };
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const btn = $('theme');
    const label = theme === 'dark' ? tr('themeLight') : tr('themeDark');
    btn.title = label; btn.setAttribute('aria-label', label);
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#111110' : '#f3f2ee');
    Object.values(RENDER).forEach((f) => f());  // Plotly reads colors at render time
    renderLive();
  }

  // Attributes and <option> texts cannot be switched by CSS: the German
  // original is kept in data-de-*, the English one comes from data-en-*.
  const ATTRS = [['enTitle', 'title'], ['enAria', 'aria-label'], ['enPh', 'placeholder']];
  function applyLang(l) {
    document.documentElement.lang = l;
    setNumberFormats();
    ATTRS.forEach(([key, attr]) => document.querySelectorAll(`[data-${key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}]`).forEach((el) => {
      const deKey = key.replace(/^en/, 'de');
      if (el.dataset[deKey] === undefined) el.dataset[deKey] = el.getAttribute(attr) || '';
      el.setAttribute(attr, l === 'en' ? el.dataset[key] : el.dataset[deKey]);
    }));
    document.querySelectorAll('option[data-en]').forEach((o) => {
      if (o.dataset.de === undefined) o.dataset.de = o.textContent;
      o.textContent = l === 'en' ? o.dataset.en : o.dataset.de;
    });
    state.hidden = {};  // series names change with the language
    $('version').textContent = state.health ? `· v${state.health.version}${state.health.netztransparenz ? ` · ${tr('ntpActive')}` : ''}` : '';
    $('year').textContent = new Date().toLocaleDateString(LOCALE(), { year: 'numeric', timeZone: 'Europe/Berlin' });
    applyTheme(document.documentElement.dataset.theme || systemTheme());  // re-labels and re-renders everything
    if (state.loading) setStatus('warn', tr('loading'), '');
    else if (PANELS.some((n) => state.data[n] || state.errors[n])) updateStatus();
  }

  async function init() {
    applyLang(lang());
    document.querySelectorAll('.js-lang').forEach((b) => b.addEventListener('click', () => {
      const next = lang() === 'de' ? 'en' : 'de';
      try { localStorage.setItem(LANG_KEY, next); } catch (_) { /* private mode: still switch for this view */ }
      applyLang(next);
    }));
    $('theme').addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem(THEME_KEY, next); } catch (_) { /* private mode: still switch for this view */ }
      applyTheme(next);
    });
    $('day').value = todayBerlin();
    $('day').max = new Date(Date.now() + 2 * 864e5).toLocaleDateString('sv-SE', { timeZone: 'Europe/Berlin' });
    // Tap anywhere on the date opens the picker (small phones hide its icon).
    $('day').addEventListener('click', () => { try { $('day').showPicker(); } catch (_) { /* older browsers: native behaviour */ } });
    $('day').addEventListener('change', () => { state.followToday = $('day').value === todayBerlin(); $('flowBorder').length = 1; state.zoom = {}; renderLive(); clearTimeout(state.dayTimer); state.dayTimer = setTimeout(loadAll, 300); });
    $('today').addEventListener('click', () => { state.followToday = true; $('day').value = todayBerlin(); state.zoom = {}; loadAll(); });
    // Back to the tab, the phone unlocked, the network back: check at once.
    const catchUp = () => {
      if (document.visibilityState !== 'visible') return;
      state.due = 0;
      state.resync = true;
      state.watchCtl?.abort();   // a request from before the pause may be dead
      tick();
      loadLive();
    };
    document.addEventListener('visibilitychange', catchUp);
    window.addEventListener('pageshow', catchUp);
    window.addEventListener('online', catchUp);
    $('refresh').addEventListener('click', loadAll);
    $('flowBorder').addEventListener('change', renderFlow);
    // Key in a chart head: show / hide that series (kept across refreshes).
    document.addEventListener('click', (ev) => {
      const b = ev.target.closest('button.key[data-chart]');
      if (!b) return;
      const set = (state.hidden[b.dataset.chart] ||= new Set());
      if (!set.delete(b.dataset.name)) set.add(b.dataset.name);
      RENDER[CHART_OWNER[b.dataset.chart]]?.();
    });
    ['fZone', 'fType', 'fState'].forEach((id) => $(id).addEventListener('change', renderNotices));
    $('fText').addEventListener('input', renderNotices);
    segment('resTech', 'resTech', renderRes);
    window.matchMedia('(prefers-color-scheme: light)').addEventListener?.('change', () => { if (!storedTheme()) applyTheme(systemTheme()); });
    // Charts that fill their panel follow its height (e.g. when the revision cells appear next door).
    const grown = new ResizeObserver((list) => list.forEach(({ target: el }) => {
      if (el._fullLayout && Math.abs(el._fullLayout.height - el.clientHeight) > 1) Plotly.Plots.resize(el);
    }));
    ['chRes', 'chResDiff', 'chLoad', 'chLoadDiff'].forEach((id) => grown.observe($(id)));
    // Rotating a phone / resizing a window across the breakpoint: re-render
    // so legend placement and tick spacing match the new width.
    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        const flipped = [...document.querySelectorAll('.js-plotly-plot')].some((el) => el.dataset.narrow !== String(isNarrow(el)));
        if (flipped) Object.values(RENDER).forEach((f) => f());
      }, 250);
    });
    try {
      const h = await getJSON('/health', 30000);
      $('authChip').classList.toggle('hidden', !!h.auth_enabled || !!h.public_ok);
      state.health = h;
      $('version').textContent = `· v${h.version}${h.netztransparenz ? ` · ${tr('ntpActive')}` : ''}`;
      state.background = !!h.background_refresh;
    } catch (_) { /* panels report their own errors */ }
    setInterval(tick, 5000);
    loadAll();
  }
  document.addEventListener('DOMContentLoaded', init);
})();
