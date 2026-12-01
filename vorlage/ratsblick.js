// Ratsblick: Suche und Filter der Monatsseite.
// Wird von app.py in jede Seite eingebettet (kein f-string, einfache Klammern).
// Sicherheit: Termintexte stammen aus fremden Quellen und landen hier nur per
// textContent im Dokument, nie per innerHTML (Audit 10.10.2026, Befund #12).

// ---------- Reine Logik (ohne DOM, per node testbar) ----------

// Kleinschreibung ohne Akzente: "Münster" -> "munster"
function rbNorm(s) {
    return (s || '').toLowerCase().replace(/ß/g, 'ss')
        .normalize('NFD').replace(/[̀-ͯ]/g, '');
}

// Suchtext mit beiden Schreibweisen: "munster muenster"
function rbSuchtext(s) {
    const klein = (s || '').toLowerCase();
    const umschrift = klein.replace(/ä/g, 'ae').replace(/ö/g, 'oe')
        .replace(/ü/g, 'ue').replace(/ß/g, 'ss');
    return rbNorm(klein) + ' ' + rbNorm(umschrift);
}

function rbWoerter(text) {
    return rbNorm(text).split(/\s+/).filter(Boolean);
}

// Zeitraum als {von, bis} (ISO-Tage, einschließlich) oder null für den ganzen Monat
function rbBereich(zeit, heute) {
    if (!zeit || !heute) return null;
    const plus = n => {
        const [j, m, t] = heute.split('-').map(Number);
        const d = new Date(Date.UTC(j, m - 1, t + n));
        return d.toISOString().slice(0, 10);
    };
    if (zeit === 'heute') return { von: heute, bis: heute };
    if (zeit === 'morgen') return { von: plus(1), bis: plus(1) };
    if (zeit === 'abheute') return { von: heute, bis: '9999-12-31' };
    if (zeit === 'woche') {
        const [j, m, t] = heute.split('-').map(Number);
        const wochentag = (new Date(Date.UTC(j, m - 1, t)).getUTCDay() + 6) % 7;   // Montag = 0
        return { von: plus(-wochentag), bis: plus(6 - wochentag) };
    }
    return null;
}

// Passt ein Termin {stadt, kreis, gremium, such, abgesagt, tag} zum Zustand?
// Kreise und Kommunen untereinander ODER, alles andere zusätzlich UND.
function rbPasst(t, z, heute) {
    if ((z.kreise.size || z.orte.size) && !z.kreise.has(t.kreis) && !z.orte.has(t.stadt)) return false;
    if (z.gremien.size && !z.gremien.has(t.gremium)) return false;
    for (const phrase of z.texte) {
        for (const w of rbWoerter(phrase)) {
            if (!t.such.includes(w)) return false;
        }
    }
    if (z.ohneAbgesagte && t.abgesagt) return false;
    const bereich = rbBereich(z.zeit, heute);
    if (bereich && (t.tag < bereich.von || t.tag > bereich.bis)) return false;
    return true;
}

// Vorschläge zur Eingabe. kreise: [{name, staedte}], gremien: Map name -> Anzahl.
// ueber: [{name, kurz, hinweis, alias}] sind die überörtlichen Quellen.
function rbVorschlaege(eingabe, kreise, gremien, z, ueber) {
    const zusatz = {};
    (ueber || []).forEach(u => { zusatz[u.name] = u; });
    const n = rbNorm(eingabe).trim();
    if (!n) return [];
    const trifft = name => rbSuchtext(name).includes(n);
    // Quelle trifft auch über Kurznamen und Suchwörter ("Kreistag", "Landschaftsverband")
    const trifftOrt = s => trifft(s) || (zusatz[s] && trifft([zusatz[s].kurz, zusatz[s].hinweis, zusatz[s].alias].join(' ')));
    const vorne = name => rbSuchtext(name).split(' ').some(teil => teil.startsWith(n)) ? 0 : 1;
    const liste = [];

    kreise.forEach(k => {
        // Gebiet mit nur einer gleichnamigen Quelle (Stadt Münster) nur als Kommune zeigen
        if (k.staedte.length === 1 && k.staedte[0] === k.name) return;
        if (z.kreise.has(k.name) || !trifft(k.name)) return;
        liste.push({ typ: 'kreis', wert: k.name, text: k.name, hinweis: k.hinweis || '', gruppe: 'Gebiete' });
    });

    const orte = [];
    kreise.forEach(k => k.staedte.forEach(s => {
        if (z.orte.has(s) || !trifftOrt(s)) return;
        const u = zusatz[s];
        const hinweis = u ? u.hinweis : (k.name === s ? '' : k.name);
        orte.push({ typ: 'ort', wert: s, text: u ? u.kurz : s, hinweis, ueber: u ? 0 : 1,
            gruppe: u ? 'Überörtlich' : 'Kommunen' });
    }));
    // Überörtliche zuerst, dann Treffer am Wortanfang
    orte.sort((a, b) => a.ueber - b.ueber || vorne(a.text) - vorne(b.text) || a.text.localeCompare(b.text, 'de'));
    liste.push(...orte.slice(0, 8));

    const gr = [];
    gremien.forEach((anzahl, name) => {
        if (z.gremien.has(name) || !trifft(name)) return;
        gr.push({ typ: 'gremium', wert: name, text: name, hinweis: anzahl + (anzahl === 1 ? ' Termin' : ' Termine'), anzahl, gruppe: 'Gremien in diesem Monat' });
    });
    gr.sort((a, b) => b.anzahl - a.anzahl || a.text.localeCompare(b.text, 'de'));

    const volltext = { typ: 'text', wert: eingabe.trim(), text: '„' + eingabe.trim() + '“', hinweis: 'in Kommune, Gremium und Ort', gruppe: 'Volltext' };
    // Trifft die Eingabe ein Gebiet oder eine Kommune, steht das oben. Sonst der Volltext.
    if (liste.length) return liste.concat(gr.slice(0, 5), [volltext]);
    return [volltext].concat(gr.slice(0, 6));
}

// Zustand <-> Query-String (?kreis=..&ort=..&gremium=..&q=..&abg=0&zeit=woche)
function rbZuQuery(z) {
    const p = new URLSearchParams();
    z.kreise.forEach(k => p.append('kreis', k));
    z.orte.forEach(o => p.append('ort', o));
    z.gremien.forEach(g => p.append('gremium', g));
    z.texte.forEach(t => p.append('q', t));
    if (z.ohneAbgesagte) p.set('abg', '0');
    if (z.zeit) p.set('zeit', z.zeit);
    return p.toString();
}

function rbAusQuery(query) {
    const p = new URLSearchParams(query || '');
    return {
        kreise: new Set(p.getAll('kreis')),
        orte: new Set(p.getAll('ort')),
        gremien: new Set(p.getAll('gremium')),
        texte: p.getAll('q').map(t => t.trim()).filter(Boolean),
        ohneAbgesagte: p.get('abg') === '0',
        zeit: ['abheute', 'heute', 'morgen', 'woche'].includes(p.get('zeit')) ? p.get('zeit') : '',
    };
}

// Kalenderdatei für einen Termin. Ortszeit ohne Zeitzone ("floating"),
// zwei Stunden Dauer, ohne Uhrzeit ganztägig.
function rbIcs(t) {
    const text = s => (s || '').replace(/\\/g, '\\\\').replace(/([,;])/g, '\\$1').replace(/\r?\n/g, '\\n');
    const tag = t.tag.replace(/-/g, '');
    const zeit = /^(\d{1,2}):(\d{2})/.exec(t.uhrzeit || '');
    const zeilen = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Ratsblick Emscher-Lippe//DE', 'BEGIN:VEVENT'];
    zeilen.push('UID:' + tag + '-' + rbNorm(t.stadt + '-' + t.gremium).replace(/[^a-z0-9]+/g, '-') + '@ratsblick');
    zeilen.push('DTSTAMP:' + tag + 'T000000Z');
    if (zeit) {
        const zwei = n => String(n).padStart(2, '0');
        const h = Number(zeit[1]);
        zeilen.push('DTSTART:' + tag + 'T' + zwei(h) + zeit[2] + '00');
        zeilen.push(h + 2 < 24 ? 'DTEND:' + tag + 'T' + zwei(h + 2) + zeit[2] + '00' : 'DTEND:' + tag + 'T235900');
    } else {
        zeilen.push('DTSTART;VALUE=DATE:' + tag);
    }
    zeilen.push('SUMMARY:' + text((t.abgesagt ? 'ABGESAGT: ' : '') + t.gremium + ' (' + t.stadt + ')'));
    if (t.ort) zeilen.push('LOCATION:' + text(t.ort));
    if (t.link) zeilen.push('URL:' + t.link.replace(/[\r\n]/g, ''));
    zeilen.push('END:VEVENT', 'END:VCALENDAR');
    return zeilen.join('\r\n') + '\r\n';
}

if (typeof module !== 'undefined') {
    module.exports = { rbNorm, rbSuchtext, rbBereich, rbPasst, rbIcs, rbVorschlaege, rbZuQuery, rbAusQuery };
}

// ---------- Seite ----------

if (typeof document !== 'undefined') (function () {
    const daten = JSON.parse(document.getElementById('rb-daten').textContent);
    const kreisNamen = new Set(daten.kreise.map(k => k.name));
    const ueber = {};
    daten.ueberoertlich.forEach(u => { ueber[u.name] = u; });

    const filterLeiste = document.getElementById('filter');
    const eingabe = document.getElementById('suche-eingabe');
    const liste = document.getElementById('suche-vorschlaege');
    const tags = document.getElementById('active-filters');
    const zaehler = document.getElementById('termine-count');
    const reset = document.getElementById('filter-reset');
    const leer = document.getElementById('keine-treffer');
    const schalterAbgesagt = document.getElementById('schalter-abgesagt');
    const zeitraum = document.getElementById('zeitraum');
    const zeitKnoepfe = Array.from(document.querySelectorAll('.zeit-knopf'));
    const menues = Array.from(document.querySelectorAll('.menue')).map(el => ({
        el, kreis: el.dataset.kreis,
        knopf: el.querySelector('.menue-knopf'), liste: el.querySelector('.menue-liste'),
        wahl: el.querySelector('.menue-wahl'),
        alle: el.querySelector('input[data-kreis]'),
        orte: Array.from(el.querySelectorAll('input[data-ort]')),
    }));

    const gruppen = Array.from(document.querySelectorAll('.datum-gruppe')).map(el => ({
        el, tag: el.id.replace('datum-', ''), zahl: el.querySelector('.datum-zahl'),
    }));
    const termine = [];
    const gremien = new Map();
    gruppen.forEach(g => g.el.querySelectorAll('.termin').forEach(el => {
        const ort = el.querySelector('.termin-ort');
        const zeit = el.querySelector('.termin-zeit');
        const link = el.querySelector('.termin-gremium a:not(.ki-btn)');
        const t = {
            ort: ort ? ort.textContent : '', uhrzeit: zeit ? zeit.textContent : '',
            link: link ? link.href : '',
            el, gruppe: g, tag: g.tag,
            stadt: el.dataset.stadt || '', kreis: el.dataset.kreis || '',
            gremium: el.dataset.gremium || '',
            abgesagt: el.classList.contains('abgesagt'),
        };
        const u = ueber[t.stadt];
        t.such = rbSuchtext([t.stadt, t.gremium, t.ort, u ? u.kurz + ' ' + u.hinweis + ' ' + u.alias : ''].join(' '));
        el.rbTermin = t;
        termine.push(t);
        if (t.gremium) gremien.set(t.gremium, (gremien.get(t.gremium) || 0) + 1);
    }));
    const kalenderLinks = {};
    document.querySelectorAll('.kal-link').forEach(a => {
        kalenderLinks[(a.getAttribute('href') || '').replace('#datum-', '')] = a;
    });

    function isoHeute() {
        const d = new Date();
        const zwei = n => String(n).padStart(2, '0');
        return d.getFullYear() + '-' + zwei(d.getMonth() + 1) + '-' + zwei(d.getDate());
    }
    const heute = isoHeute();
    // Zeitraum-Schalter nur im laufenden Monat
    const container = document.querySelector('.container');
    const laufenderMonat = (container.dataset.monat || '') === heute.slice(0, 7);
    zeitraum.hidden = !laufenderMonat;

    // --- Zustand aus der Adresse. Ein neuer Besuch ohne Parameter zeigt alles:
    // nichts wird im Browser gemerkt, damit kein alter Filter Termine verdeckt.
    let zustand;
    (function laden() {
        zustand = rbAusQuery(location.search);
        // Unbekannte Gebiete und Kommunen (alte Links) verwerfen
        zustand.kreise.forEach(k => { if (!kreisNamen.has(k)) zustand.kreise.delete(k); });
        const alleOrte = new Set([].concat(...daten.kreise.map(k => k.staedte)));
        zustand.orte.forEach(o => { if (!alleOrte.has(o)) zustand.orte.delete(o); });
        if (!laufenderMonat) zustand.zeit = '';
    })();
    let entwurf = '';   // Text im Suchfeld, filtert schon beim Tippen

    function merken() {
        const query = rbZuQuery(zustand);
        try {
            history.replaceState(null, '', location.pathname + (query ? '?' + query : '') + location.hash);
        } catch (e) { /* file:// in manchen Browsern */ }
        // Monatsnavigation nimmt den Filter mit
        document.querySelectorAll('.nav-btn:not(.disabled)').forEach(a => {
            if (!a.dataset.basis) a.dataset.basis = a.getAttribute('href');
            const weiter = rbZuQuery(Object.assign({}, zustand, { zeit: '' }));
            a.setAttribute('href', a.dataset.basis + (weiter ? '?' + weiter : ''));
        });
    }

    function tag(text, entfernen) {
        const el = document.createElement('span');
        el.className = 'filter-tag';
        el.textContent = text;
        const knopf = document.createElement('button');
        knopf.type = 'button';
        knopf.textContent = '×';
        knopf.setAttribute('aria-label', text + ' entfernen');
        knopf.addEventListener('click', entfernen);
        el.appendChild(knopf);
        return el;
    }

    function ortText(name) {
        return ueber[name] ? ueber[name].kurz : name;
    }

    function zeichneTags() {
        const neu = [];
        zustand.kreise.forEach(k => neu.push(tag(k, () => { zustand.kreise.delete(k); anwenden(); })));
        zustand.orte.forEach(o => neu.push(tag(ortText(o), () => { zustand.orte.delete(o); anwenden(); })));
        zustand.gremien.forEach(g => neu.push(tag('Gremium: ' + g, () => { zustand.gremien.delete(g); anwenden(); })));
        zustand.texte.forEach((t, i) => neu.push(tag('Text: „' + t + '“', () => { zustand.texte.splice(i, 1); anwenden(); })));
        tags.replaceChildren(...neu);
        menues.forEach(m => {
            const ganz = zustand.kreise.has(m.kreis);
            m.alle.checked = ganz;
            let gewaehlt = 0;
            m.orte.forEach(o => {
                const an = zustand.orte.has(o.dataset.ort);
                if (an) gewaehlt++;
                // Ist das ganze Gebiet gewählt, sind die einzelnen Einträge mit drin
                o.checked = ganz || an;
                o.disabled = ganz;
            });
            m.wahl.textContent = ganz ? 'alle' : String(gewaehlt);
            m.wahl.hidden = !(ganz || gewaehlt);
            m.el.classList.toggle('menue-aktiv', ganz || gewaehlt > 0);
        });
        schalterAbgesagt.setAttribute('aria-pressed', zustand.ohneAbgesagte ? 'true' : 'false');
        zeitKnoepfe.forEach(k => k.setAttribute('aria-pressed', (k.dataset.zeit || '') === zustand.zeit ? 'true' : 'false'));
        reset.hidden = !(rbZuQuery(zustand) || entwurf);
    }

    // Einzige Stelle, die Termine ein- und ausblendet (immer über .hidden)
    function anwenden() {
        const wirksam = Object.assign({}, zustand, {
            texte: entwurf ? zustand.texte.concat([entwurf]) : zustand.texte,
        });
        let sichtbar = 0;
        gruppen.forEach(g => { g.sichtbar = 0; });
        termine.forEach(t => {
            const ok = rbPasst(t, wirksam, heute);
            t.el.classList.toggle('hidden', !ok);
            if (ok) { sichtbar++; t.gruppe.sichtbar++; }
        });
        gruppen.forEach(g => {
            g.el.classList.toggle('hidden', g.sichtbar === 0);
            const link = kalenderLinks[g.tag];
            if (link) link.classList.toggle('kal-aus', g.sichtbar === 0);
            if (g.zahl) g.zahl.textContent = g.sichtbar + (g.sichtbar === 1 ? ' Termin' : ' Termine');
        });
        zaehler.textContent = sichtbar;
        if (leer) leer.hidden = !(termine.length > 0 && sichtbar === 0);
        zeichneTags();
        merken();
    }

    // --- Vorschlagsliste (Combobox)
    let vorschlaege = [];
    let aktiv = -1;

    function schliesseListe() {
        liste.hidden = true;
        liste.replaceChildren();
        vorschlaege = [];
        aktiv = -1;
        eingabe.setAttribute('aria-expanded', 'false');
        eingabe.removeAttribute('aria-activedescendant');
    }

    function markiere(i) {
        aktiv = i;
        liste.querySelectorAll('[role="option"]').forEach((el, n) => {
            el.setAttribute('aria-selected', n === i ? 'true' : 'false');
            if (n === i) {
                eingabe.setAttribute('aria-activedescendant', el.id);
                el.scrollIntoView({ block: 'nearest' });
            }
        });
    }

    function zeichneListe() {
        vorschlaege = rbVorschlaege(eingabe.value, daten.kreise, gremien, zustand, daten.ueberoertlich);
        if (!vorschlaege.length) { schliesseListe(); return; }
        const teile = [];
        let gruppe = null;
        vorschlaege.forEach((v, i) => {
            if (v.gruppe !== gruppe) {
                gruppe = v.gruppe;
                const kopf = document.createElement('li');
                kopf.className = 'vorschlag-gruppe';
                kopf.setAttribute('role', 'presentation');
                kopf.textContent = gruppe;
                teile.push(kopf);
            }
            const li = document.createElement('li');
            li.id = 'vorschlag-' + i;
            li.className = 'vorschlag';
            li.setAttribute('role', 'option');
            const name = document.createElement('span');
            name.className = 'vorschlag-text';
            name.textContent = v.text;
            li.appendChild(name);
            if (v.hinweis) {
                const hinweis = document.createElement('span');
                hinweis.className = 'vorschlag-hinweis';
                hinweis.textContent = v.hinweis;
                li.appendChild(hinweis);
            }
            // mousedown statt click: sonst schließt das blur die Liste vorher
            li.addEventListener('mousedown', e => { e.preventDefault(); waehle(i); });
            teile.push(li);
        });
        liste.replaceChildren(...teile);
        liste.hidden = false;
        eingabe.setAttribute('aria-expanded', 'true');
        markiere(0);
    }

    function waehle(i) {
        const v = vorschlaege[i];
        if (!v) return;
        if (v.typ === 'kreis') zustand.kreise.add(v.wert);
        else if (v.typ === 'ort') zustand.orte.add(v.wert);
        else if (v.typ === 'gremium') zustand.gremien.add(v.wert);
        else if (v.wert && !zustand.texte.includes(v.wert)) zustand.texte.push(v.wert);
        eingabe.value = '';
        entwurf = '';
        schliesseListe();
        anwenden();
    }

    eingabe.addEventListener('input', () => {
        entwurf = eingabe.value.trim();
        zeichneListe();
        anwenden();
    });
    eingabe.addEventListener('focus', () => { if (eingabe.value.trim()) zeichneListe(); });
    eingabe.addEventListener('blur', schliesseListe);
    eingabe.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            if (liste.hidden) { zeichneListe(); return; }
            e.preventDefault();
            const n = vorschlaege.length;
            markiere((aktiv + (e.key === 'ArrowDown' ? 1 : n - 1)) % n);
        } else if (e.key === 'Enter') {
            if (!liste.hidden && aktiv >= 0) { e.preventDefault(); waehle(aktiv); }
        } else if (e.key === 'Escape') {
            if (!liste.hidden) { e.preventDefault(); schliesseListe(); }
        } else if (e.key === 'Backspace' && eingabe.value === '') {
            // Leeres Feld: letzte Auswahl zurücknehmen
            if (zustand.texte.length) zustand.texte.pop();
            else if (zustand.gremien.size) zustand.gremien.delete(Array.from(zustand.gremien).pop());
            else if (zustand.orte.size) zustand.orte.delete(Array.from(zustand.orte).pop());
            else if (zustand.kreise.size) zustand.kreise.delete(Array.from(zustand.kreise).pop());
            else return;
            anwenden();
        }
    });

    // --- Aufklappmenüs je Gebiet
    function schliesseMenues(ausser) {
        menues.forEach(m => {
            if (m === ausser) return;
            m.liste.hidden = true;
            m.knopf.setAttribute('aria-expanded', 'false');
        });
    }
    menues.forEach(m => {
        m.knopf.addEventListener('click', () => {
            const oeffnen = m.liste.hidden;
            schliesseMenues(m);
            m.liste.hidden = !oeffnen;
            m.knopf.setAttribute('aria-expanded', oeffnen ? 'true' : 'false');
        });
        m.alle.addEventListener('change', () => {
            if (m.alle.checked) {
                zustand.kreise.add(m.kreis);
                // Einzelne Einträge des Gebiets sind damit überflüssig
                m.orte.forEach(o => zustand.orte.delete(o.dataset.ort));
            } else {
                zustand.kreise.delete(m.kreis);
            }
            anwenden();
        });
        m.orte.forEach(o => o.addEventListener('change', () => {
            if (o.checked) zustand.orte.add(o.dataset.ort); else zustand.orte.delete(o.dataset.ort);
            anwenden();
        }));
        m.el.addEventListener('keydown', e => {
            if (e.key === 'Escape' && !m.liste.hidden) { schliesseMenues(); m.knopf.focus(); }
        });
    });
    document.addEventListener('click', e => {
        if (!e.target.closest('.menue')) schliesseMenues();
    });
    schalterAbgesagt.addEventListener('click', () => { zustand.ohneAbgesagte = !zustand.ohneAbgesagte; anwenden(); });
    zeitKnoepfe.forEach(k => k.addEventListener('click', () => { zustand.zeit = k.dataset.zeit || ''; anwenden(); }));
    reset.addEventListener('click', () => {
        zustand = rbAusQuery('');
        eingabe.value = '';
        entwurf = '';
        schliesseListe();
        anwenden();
    });

    anwenden();

    // Kalenderdatei je Termin
    document.getElementById('termine-container').addEventListener('click', e => {
        const knopf = e.target.closest('.ics-btn');
        if (!knopf) return;
        const t = knopf.closest('.termin').rbTermin;
        if (!t) return;
        const url = URL.createObjectURL(new Blob([rbIcs(t)], { type: 'text/calendar;charset=utf-8' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'ratsblick-' + t.tag + '-' + rbNorm(t.stadt).replace(/[^a-z0-9]+/g, '-') + '.ics';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    });

    // Auf dem Telefon ist der Monatskalender zugeklappt, sonst immer offen
    const klapp = document.getElementById('kal-klapp');
    if (klapp && window.matchMedia) {
        const schmal = window.matchMedia('(max-width: 600px)');
        const stelle = () => { klapp.open = !schmal.matches; };
        stelle();
        schmal.addEventListener('change', stelle);
    }

    // Höhe der klebenden Suchleiste: Datumsköpfe kleben direkt darunter
    function messeLeiste() {
        document.documentElement.style.setProperty('--leiste-hoehe', filterLeiste.offsetHeight + 'px');
    }
    messeLeiste();
    if ('ResizeObserver' in window) new ResizeObserver(messeLeiste).observe(filterLeiste);

    // Schatten, sobald die Suchleiste oben klebt
    if ('IntersectionObserver' in window) {
        new IntersectionObserver(
            ([e]) => filterLeiste.classList.toggle('is-sticky', e.intersectionRatio < 1),
            { threshold: [1] }
        ).observe(filterLeiste);
    }

    // Zum heutigen oder nächsten sichtbaren Datum springen (nur ohne Anker in der Adresse)
    if (!window.location.hash) {
        const ziel = gruppen.find(g => g.tag >= heute && g.sichtbar > 0);
        if (ziel) {
            const top = ziel.el.getBoundingClientRect().top + window.scrollY - filterLeiste.offsetHeight - 8;
            window.scrollTo({ top, behavior: 'smooth' });
        }
    }
})();
