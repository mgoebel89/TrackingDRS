// Extras: Lastenheft (frueher Mindmap, mit Versionen) und Dokumente (Lehrkraft laedt hoch, Team sieht sie im Reiter "Projekt")
// und Lehrernotizen (nur Lehrkraefte).
// Lehrkraft: Karten im Reiter "Projekt & Team". Fotos gibt es nur noch ueber die Tafel (der Reiter "Fotos" ist entfallen).
'use strict';

const Extras = (() => {
  const el = T.el;

  function dateiLesen(datei) {
    return new Promise((ok, fehler) => {
      const leser = new FileReader();
      leser.onload = () => ok(String(leser.result).split(',')[1] || '');
      leser.onerror = () => fehler(new Error('Die Datei konnte nicht gelesen werden.'));
      leser.readAsDataURL(datei);
    });
  }

  function bildGross(url, titel) { T.bildGross(url, titel); }

  function groesse(n) {
    return n >= 1024 * 1024 ? (n / 1024 / 1024).toFixed(1).replace('.', ',') + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
  }

  // --- Lastenheft (0.22.0): jede hochgeladene Datei ist eine Version; die neueste steht oben, darunter die aelteren ---

  // versionen: neueste zuerst (Lehrkraft: auch geloeschte). knoepfe(v): Knoepfe der Lehrkraft je Version oder null.
  function lastenheftAnsicht(versionen, basis, lehrkraft, knoepfe) {
    const da = versionen.filter(v => !v.geloescht), weg = versionen.filter(v => v.geloescht);
    const url = v => basis + '/lastenheft/' + v.id;
    const neuChip = v => {
      if (lehrkraft) return el('span', { class: 'leise klein-text', text: v.team_gesehen ? 'vom Team geöffnet ' + T.zeitText(v.team_gesehen) : 'vom Team noch nicht geöffnet' });
      return v.neu ? el('span', { class: 'chip gelb lh-neu', text: 'neu' }) : null;
    };
    const laden = v => el('a', { class: 'knopf', href: url(v), download: v.dateiname, 'aria-label': v.dateiname + ' herunterladen',
      onclick: ev => { if (!lehrkraft) { const c = ev.currentTarget.closest('.lh-version'); const n = c && c.querySelector('.lh-neu'); if (n) n.remove(); } } }, 'Herunterladen');
    const zeile = (v, gross) => el('div', { class: 'dok lh-version' + (gross ? ' lh-aktuell' : '') },
      el('span', { class: 'chip dok-art', text: v.art }),
      el('div', { class: 'dok-text' },
        el('div', {}, el('b', { text: v.titel }), ' ', el('span', { class: 'chip blau', text: 'Version ' + v.version }), ' ', v.geloescht ? null : neuChip(v)),
        el('div', { class: 'leise klein-text', text: v.dateiname + (v.groesse ? ' · ' + groesse(v.groesse) : '') + ' · ' + T.zeitText(v.erstellt) +
          (v.geloescht ? ' · gelöscht ' + T.zeitText(v.geloescht) + (v.geloescht_von ? ' von ' + v.geloescht_von.toUpperCase() : '') : '') }),
        gross && v.bild ? el('figure', { class: 'mindmap' }, el('img', { src: url(v) + '?ansehen=1', alt: v.titel,
          onclick: () => bildGross(url(v) + '?ansehen=1', v.titel) })) : null),
      el('span', { class: 'dok-knoepfe' }, laden(v), knoepfe ? knoepfe(v) : null));
    if (!da.length && !weg.length) return el('div', { class: 'leise klein-text', text: 'Noch kein Lastenheft hinterlegt.' });
    return el('div', { class: 'stapel-eng' },
      da.length ? zeile(da[0], true) : el('div', { class: 'leise klein-text', text: 'Alle Versionen sind gelöscht.' }),
      da.length > 1 ? el('details', { class: 'lh-aeltere' }, el('summary', { text: 'Ältere Versionen (' + (da.length - 1) + ')' }),
        el('div', { class: 'dok-liste' }, da.slice(1).map(v => zeile(v, false)))) : null,
      weg.length ? el('details', { class: 'lh-aeltere' }, el('summary', { text: 'Gelöschte Versionen (' + weg.length + ')' }),
        el('p', { class: 'leise klein-text', text: 'Sieht das Team nicht. Die Datei bleibt auf dem Server und in der Sicherung.' }),
        el('div', { class: 'dok-liste' }, weg.map(v => zeile(v, false)))) : null);
  }

  // --- Dokumente (Datenblaetter usw.): Lehrkraft laedt hoch und ordnet Projekte zu, das Team laedt herunter ---

  function dokumentZeile(dok, url, knoepfe) {
    return el('div', { class: 'dok' },
      el('span', { class: 'chip dok-art', text: dok.art }),
      el('div', { class: 'dok-text' }, el('b', { text: dok.titel }),
        dok.beschreibung ? el('div', { class: 'klein-text', text: dok.beschreibung }) : null,
        el('div', { class: 'leise klein-text', text: dok.dateiname + ' · ' + groesse(dok.groesse) + ' · ' + T.zeitText(dok.erstellt) +
          (dok.projekte && dok.projekte.length > 1 ? ' · auch in ' + (dok.projekte.length - 1 === 1 ? '1 weiteren Projekt' : (dok.projekte.length - 1) + ' weiteren Projekten') : '') })),
      el('span', { class: 'dok-knoepfe' }, el('a', { class: 'knopf', href: url, download: dok.dateiname, 'aria-label': dok.titel + ' herunterladen' }, 'Herunterladen'), knoepfe));
  }

  // Haekchen fuer weitere Projekte (gleiche Klasse steht vorn)
  function projektWahl(alle, gewaehlt) {
    if (!alle.length) return null;
    const boxen = alle.map(p => ({ id: p.id, box: el('input', { type: 'checkbox', checked: gewaehlt.includes(p.id) }), p }));
    const ort = el('fieldset', { class: 'dok-projekte' }, el('legend', { text: 'Auch in diesen Projekten' }),
      el('div', { class: 'zeile' },
        el('button', { type: 'button', class: 'leicht', onclick: () => boxen.forEach(b => { b.box.checked = true; }) }, 'alle'),
        el('button', { type: 'button', class: 'leicht', onclick: () => boxen.forEach(b => { b.box.checked = false; }) }, 'keine')),
      el('div', { class: 'dok-projekt-liste' }, boxen.map(b => el('label', { class: 'haken' }, b.box, b.p.titel,
        el('span', { class: 'leise klein-text', text: ' ' + b.p.klasse })))));
    return { ort, ids: () => boxen.filter(b => b.box.checked).map(b => b.id) };
  }

  function dokumenteKarte(pid, archiviert) {
    const basis = '/api/projekte/' + pid;
    const ort = el('div', { class: 'stapel-eng' });
    let D = null;

    async function hochladen(dateien) {
      const titel = el('input', { maxlength: '200', value: dateien.length === 1 ? dateien[0].name.replace(/\.[^.]+$/, '') : '' });
      const beschreibung = el('textarea', { rows: '2', maxlength: '500', placeholder: 'freiwillig, z. B. wofür das Datenblatt gebraucht wird' });
      const wahl = projektWahl(D.dokument_projekte, []);
      const zuGross = [...dateien].filter(f => f.size > 20 * 1024 * 1024);
      if (zuGross.length) { T.meldung('Zu groß (höchstens 20 MB): ' + zuGross.map(f => f.name).join(', '), true); return; }
      const ok = await T.dialog({
        titel: dateien.length === 1 ? 'Dokument hochladen' : dateien.length + ' Dokumente hochladen', knopf: 'Hochladen',
        inhalt: el('div', { class: 'felder' },
          el('ul', { class: 'dok-dateien' }, [...dateien].map(f => el('li', { text: f.name + ' (' + groesse(f.size) + ')' }))),
          dateien.length === 1 ? T.feld('Titel', titel, 'so sieht das Team das Dokument') : el('p', { class: 'leise klein-text', text: 'Als Titel gilt jeweils der Dateiname; ändern kannst du ihn danach mit „Bearbeiten“.' }),
          T.feld('Beschreibung', beschreibung),
          wahl ? wahl.ort : null),
        speichern: async () => {
          for (const f of dateien) {
            D = await T.api('POST', basis + '/dokumente', { inhalt: await dateiLesen(f), dateiname: f.name,
              titel: dateien.length === 1 ? titel.value : '', beschreibung: beschreibung.value, projekte: wahl ? wahl.ids() : [] });
          }
          return true;
        },
      });
      if (ok) { zeichnen(); T.meldung(dateien.length === 1 ? 'Dokument hochgeladen.' : dateien.length + ' Dokumente hochgeladen.'); }
      else if (D) zeichnen();
    }

    async function bearbeiten(dok) {
      const titel = el('input', { required: true, maxlength: '200', value: dok.titel });
      const beschreibung = el('textarea', { rows: '2', maxlength: '500' });
      beschreibung.value = dok.beschreibung;
      const wahl = projektWahl(D.dokument_projekte, (dok.projekte || []).map(p => p.id));
      const ok = await T.dialog({
        titel: 'Dokument bearbeiten',
        inhalt: el('div', { class: 'felder' }, el('p', { class: 'leise klein-text', text: dok.dateiname }),
          T.feld('Titel', titel), T.feld('Beschreibung', beschreibung),
          wahl ? wahl.ort : null,
          wahl ? el('p', { class: 'leise klein-text', text: 'Titel und Beschreibung gelten in allen Projekten mit diesem Dokument. Ein Haken weg nimmt es aus dem Projekt.' }) : null),
        speichern: async () => {
          D = await T.api('POST', basis + '/dokumente/' + dok.id, Object.assign({ titel: titel.value, beschreibung: beschreibung.value },
            wahl ? { projekte: wahl.ids() } : {}));
          return true;
        },
      });
      if (ok) { zeichnen(); T.meldung('Gespeichert.'); }
    }

    async function entfernen(dok) {
      const weitere = dok.projekte && dok.projekte.length > 1;
      const ok = await T.dialog({
        titel: 'Dokument entfernen?', knopf: 'Entfernen', gefaehrlich: true,
        inhalt: el('p', { text: '„' + dok.titel + '“ verschwindet aus diesem Projekt.' + (weitere ? ' Die anderen Projekte behalten es.' : '') }),
        speichern: async () => { D = await T.api('POST', basis + '/dokumente/' + dok.id, { entfernen: true }); return true; },
      });
      if (ok) { zeichnen(); T.meldung('Entfernt.'); }
    }

    function zeichnen() {
      const datei = el('input', { type: 'file', multiple: true, hidden: true, accept: D.dokument_endungen.map(e => '.' + e).join(',') });
      datei.addEventListener('change', () => { if (datei.files.length) hochladen(datei.files); });
      T.setzen(ort,
        D.dokumente.length ? el('div', { class: 'dok-liste' }, D.dokumente.map(dok => dokumentZeile(dok, basis + '/dokumente/' + dok.id,
          archiviert ? null : [el('button', { type: 'button', class: 'leicht', onclick: () => bearbeiten(dok) }, 'Bearbeiten'),
            el('button', { type: 'button', class: 'leicht', onclick: () => entfernen(dok) }, 'Entfernen')])))
          : el('div', { class: 'leise klein-text', text: 'Noch keine Dokumente.' }),
        archiviert ? null : el('div', { class: 'zeile' },
          el('button', { type: 'button', onclick: () => datei.click() }, '+ Dokumente hochladen'), datei,
          el('span', { class: 'leise klein-text', text: 'Datenblätter, Anleitungen, Vorlagen: PDF, Bilder, Office, ZIP, CAD (STEP, STL, DXF) bis 20 MB. ' +
            'Das Team sieht sie im Reiter „Projekt“.' })));
    }

    (async () => {
      try { D = await T.api('GET', basis + '/extras'); zeichnen(); }
      catch (e) { T.setzen(ort, el('div', { class: 'leer', text: e.message })); }
    })();
    return el('section', { class: 'karte stapel-eng' }, el('h2', { class: 'dreieck', text: 'Dokumente' }), ort);
  }

  // --- Lehrkraft: Karten auf der Projektseite ---

  function lehrerKarten(pid, archiviert) {
    const basis = '/api/projekte/' + pid;
    const lastenheftOrt = el('div'), notizOrt = el('div');
    let D = null;

    async function senden(pfad, daten, meldung) {
      try { D = await T.api('POST', basis + pfad, daten); zeichnen(); if (meldung) T.meldung(meldung); return true; }
      catch (e) { T.meldung(e.message, true); return false; }
    }

    async function lastenheftHochladen(f) {
      if (f.size > 20 * 1024 * 1024) { T.meldung('Zu groß (höchstens 20 MB): ' + f.name, true); return; }
      const endung = (f.name.match(/\.([^.]+)$/) || [, ''])[1].toLowerCase();
      if (!D.lastenheft_endungen.includes(endung)) {
        T.meldung('Bitte das Lastenheft als PDF oder Office-Datei hochladen (' + D.lastenheft_endungen.map(e => '.' + e).join(', ') + ').', true);
        return;
      }
      const naechste = D.lastenheft.reduce((m, v) => Math.max(m, v.version), 0) + 1;
      const titel = el('input', { required: true, maxlength: '120', value: f.name.replace(/\.[^.]+$/, '') });
      const ok = await T.dialog({
        titel: 'Lastenheft hochladen', knopf: 'Hochladen',
        inhalt: el('div', { class: 'felder' },
          el('p', { text: f.name + ' (' + groesse(f.size) + ') wird Version ' + naechste + '.' + (naechste > 1 ? ' Die bisherigen Versionen bleiben erhalten.' : '') }),
          T.feld('Name', titel, 'so heißt die Datei beim Herunterladen (.' + endung + ' kommt dazu)')),
        speichern: async () => {
          D = await T.api('POST', basis + '/lastenheft', { inhalt: await dateiLesen(f), dateiname: f.name, titel: titel.value });
          return true;
        },
      });
      if (ok) { zeichnen(); T.meldung('Lastenheft Version ' + naechste + ' hochgeladen.'); }
    }

    async function umbenennen(v) {
      const titel = el('input', { required: true, maxlength: '120', value: v.titel });
      const ok = await T.dialog({
        titel: 'Version ' + v.version + ' umbenennen',
        inhalt: el('div', { class: 'felder' }, T.feld('Name', titel, 'so heißt die Datei beim Herunterladen (.' + v.endung + ' kommt dazu)')),
        speichern: async () => { D = await T.api('POST', basis + '/lastenheft/' + v.id, { titel: titel.value }); return true; },
      });
      if (ok) { zeichnen(); T.meldung('Umbenannt.'); }
    }

    async function loeschen(v) {
      const ok = await T.dialog({
        titel: 'Version ' + v.version + ' löschen?', knopf: 'Löschen', gefaehrlich: true,
        inhalt: el('p', { text: '„' + v.dateiname + '“ verschwindet für das Team. Die Datei bleibt auf dem Server; unter „Gelöschte Versionen“ kannst du sie zurückholen.' }),
        speichern: async () => { D = await T.api('POST', basis + '/lastenheft/' + v.id, { loeschen: true }); return true; },
      });
      if (ok) { zeichnen(); T.meldung('Gelöscht.'); }
    }

    function zeichnen() {
      const datei = el('input', { type: 'file', accept: D.lastenheft_endungen.map(e => '.' + e).join(','), hidden: true });
      datei.addEventListener('change', () => { if (datei.files.length) lastenheftHochladen(datei.files[0]); });
      const knoepfe = archiviert ? null : v => v.geloescht
        ? [el('button', { type: 'button', class: 'leicht', onclick: () => senden('/lastenheft/' + v.id, { zurueckholen: true }, 'Zurückgeholt.') }, 'Zurückholen')]
        : [el('button', { type: 'button', class: 'leicht', onclick: () => umbenennen(v) }, 'Umbenennen'),
          el('button', { type: 'button', class: 'leicht', onclick: () => loeschen(v) }, 'Löschen')];
      T.setzen(lastenheftOrt, lastenheftAnsicht(D.lastenheft, basis, true, knoepfe), archiviert ? null : el('div', { class: 'zeile' },
        el('button', { type: 'button', onclick: () => datei.click() }, D.lastenheft.length ? '+ Neue Version hochladen' : '+ Lastenheft hochladen'), datei,
        el('span', { class: 'leise klein-text', text: 'PDF oder Office (Word, odt, rtf) bis 20 MB. Das Team sieht es im Reiter „Projekt“, eine neue Version mit „neu“.' })));
      const eigene = D.notizen.filter(n => n.art === 'notiz').length;
      T.setzen(notizOrt,
        el('p', { class: 'leise klein-text', text: 'Lehrernotizen stehen im gemeinsamen Zeitstrahl unter „Notizen“. Alle Lehrkräfte sehen sie, das Team nie.' }),
        el('div', { class: 'zeile' }, el('a', { class: 'knopf', href: '#notizen/projekt/' + pid },
          eigene ? 'Notizen zu diesem Projekt (' + eigene + ')' : 'Notizen zu diesem Projekt'),
          el('span', { class: 'leise klein-text', text: 'Neue Notiz dort mit „+ Neue Notiz“, das Projekt ist schon gewählt.' })));
    }

    (async () => {
      try { D = await T.api('GET', basis + '/extras'); zeichnen(); }
      catch (e) { T.setzen(lastenheftOrt, el('div', { class: 'leer', text: e.message })); }
    })();

    return [
      el('section', { class: 'karte stapel-eng' }, el('h2', { class: 'dreieck', text: 'Lastenheft' }), lastenheftOrt),
      dokumenteKarte(pid, archiviert),
      el('section', { class: 'karte stapel-eng notizkarte' }, el('h2', { class: 'dreieck', text: 'Lehrernotizen' }), notizOrt)];
  }

  // --- Team ---

  // Lastenheft und Dokumente fuer den Reiter "Projekt" (Dokumente nur, wenn es welche gibt)
  async function teamKarten(basis) {
    try {
      const d = await T.api('GET', basis + '/extras');
      return [el('section', { class: 'karte stapel-eng', id: 'lastenheft' }, el('h2', { class: 'dreieck', text: 'Lastenheft' }), lastenheftAnsicht(d.lastenheft, basis, false, null)),
        d.dokumente.length ? el('section', { class: 'karte stapel-eng', id: 'dokumente' }, el('h2', { class: 'dreieck', text: 'Dokumente' }),
          el('p', { class: 'leise klein-text', text: 'Von eurer Lehrkraft für das Projekt: Datenblätter, Anleitungen, Vorlagen.' }),
          el('div', { class: 'dok-liste' }, d.dokumente.map(dok => dokumentZeile(dok, basis + '/dokumente/' + dok.id, null)))) : null].filter(Boolean);
    } catch (e) { return []; }
  }

  return { lehrerKarten, teamKarten, dateiLesen };
})();
