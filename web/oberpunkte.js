// Oberpunkte (Phasen) des Tracking-Sheets eines Projekts: umbenennen, ergaenzen, verschieben, entfernen (die Taetigkeiten
// wandern dabei in einen anderen Oberpunkt), Standard wiederherstellen. Lehrkraft: Karte auf der Projektseite, dazu der
// Schalter, ob das Team sie aendern darf. Team: im Tracking-Sheet ueber den Knopf "Oberpunkte" (solange erlaubt).
'use strict';

const Oberpunkte = (() => {
  const { el } = T;

  // basis: '/api/projekte/<id>/phasen' oder '/api/t/<token>/phasen'; lehrkraft: Schalter und "Als Vorlage speichern"
  function karte({ basis, lehrkraft, vorlageSpeichern, beiAenderung, mitTitel = true }) {
    const ort = el('section', { class: (mitTitel ? 'karte ' : '') + 'stapel-eng oberpunkte' });
    let D = null, weg = null;

    async function senden(daten, meldung) {
      try {
        D = await T.api('POST', basis, daten); weg = null; zeichnen();
        if (meldung) T.meldung(meldung);
        if (beiAenderung) beiAenderung();
        return true;
      } catch (e) { T.meldung(e.message, true); return false; }
    }

    const gesperrt = () => D.archiviert || (!lehrkraft && !D.team_darf);

    function zeile(ph, i) {
      const name = el('input', { value: ph.name, maxlength: '60', 'aria-label': 'Name des Oberpunkts ' + (i + 1), disabled: gesperrt() });
      const speichern = () => {
        const neu = name.value.trim();
        if (!neu) { name.value = ph.name; return; }
        if (neu !== ph.name) senden({ aktion: 'umbenennen', phase_id: ph.id, name: neu }, 'Umbenannt.');
      };
      name.addEventListener('change', speichern);
      name.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); name.blur(); } });
      const knopf = (symbol, titel, f, aus) => el('button', { type: 'button', class: 'leicht', title: titel,
        'aria-label': titel + ': ' + ph.name, disabled: aus || gesperrt(), onclick: f }, symbol);
      const reihe = el('div', { class: 'ob-zeile' },
        el('span', { class: 'ob-nr', text: String(i + 1), 'aria-hidden': 'true' }), name,
        el('span', { class: 'leise klein-text', text: ph.taetigkeiten === 1 ? '1 Tätigkeit' : ph.taetigkeiten + ' Tätigkeiten' }),
        el('span', { class: 'ob-knoepfe' },
          knopf('↑', 'nach oben', () => senden({ aktion: 'verschieben', phase_id: ph.id, richtung: -1 }), i === 0),
          knopf('↓', 'nach unten', () => senden({ aktion: 'verschieben', phase_id: ph.id, richtung: 1 }), i === D.phasen.length - 1),
          knopf('✕', 'entfernen', () => {
            if (!ph.alle) senden({ aktion: 'entfernen', phase_id: ph.id }, 'Oberpunkt entfernt.');
            else { weg = ph.id; zeichnen(); }
          }, D.phasen.length === 1)));
      if (weg !== ph.id) return reihe;
      const ziel = el('select', { 'aria-label': 'Ziel für die Tätigkeiten' }, D.phasen.filter(x => x.id !== ph.id).map(x => el('option', { value: String(x.id), text: x.name })));
      return [reihe, el('div', { class: 'ob-weg', role: 'group', 'aria-label': 'Oberpunkt entfernen' },
        el('span', { text: '„' + ph.name + '“ hat ' + (ph.alle === 1 ? '1 Tätigkeit' : ph.alle + ' Tätigkeiten') + '. Verschieben nach' }), ziel,
        el('button', { type: 'button', class: 'haupt', onclick: () => senden({ aktion: 'entfernen', phase_id: ph.id, ziel_id: Number(ziel.value) },
          'Tätigkeiten verschoben, Oberpunkt entfernt.') }, 'Verschieben und entfernen'),
        el('button', { type: 'button', onclick: () => { weg = null; zeichnen(); } }, 'Abbrechen'))];
    }

    async function standard() {
      const ok = await T.dialog({ titel: 'Standard wiederherstellen?', knopf: 'Wiederherstellen',
        inhalt: el('p', { text: 'Die Oberpunkte heißen danach wieder ' + D.standard.join(', ') + '. Gleichnamige behalten ihre Tätigkeiten, ' +
          'die übrigen werden der Reihe nach umbenannt. Was übrig bleibt, geht im Oberpunkt davor auf. Keine Tätigkeit geht verloren.' }),
        speichern: async () => { D = await T.api('POST', basis, { aktion: 'standard' }); return true; } });
      if (ok) { weg = null; zeichnen(); T.meldung('Standard wiederhergestellt.'); if (beiAenderung) beiAenderung(); }
    }

    function schalter() {
      const box = el('input', { type: 'checkbox', checked: D.team_darf, disabled: D.archiviert,
        onchange: () => senden({ aktion: 'team_erlauben', wert: box.checked }, box.checked ? 'Das Team darf die Oberpunkte ändern.' : 'Für das Team gesperrt.') });
      return el('label', { class: 'haken' }, box, 'Team darf die Oberpunkte ändern');
    }

    function zeichnen() {
      const hinweis = lehrkraft
        ? 'Gelten sofort für Team, Excel und PDF. Umbenennen: Namen anklicken und tippen. Jede Änderung steht im Verlauf.'
        : D.team_darf ? 'Gilt sofort für euer Tracking-Sheet. Umbenennen: Namen antippen und tippen. Beim Entfernen wandern die Tätigkeiten in einen anderen Oberpunkt, nichts geht verloren.'
          : 'Die Lehrkraft hat das Ändern der Oberpunkte für euer Projekt gesperrt.';
      T.setzen(ort,
        mitTitel ? el('div', { class: 'zeile' }, el('h2', { class: 'dreieck', text: 'Oberpunkte des Tracking-Sheets' }),
          el('span', { class: 'chip ' + (D.ist_standard ? 'gruen' : 'gelb'), text: D.ist_standard ? 'Standard' : 'angepasst' })) : null,
        el('p', { class: 'leise klein-text', text: hinweis }),
        lehrkraft ? schalter() : null,
        el('div', { class: 'ob-liste' }, D.phasen.map(zeile)),
        gesperrt() ? null : el('div', { class: 'zeile' },
          el('button', { type: 'button', onclick: async () => {
            if (await senden({ aktion: 'neu', name: 'Neuer Oberpunkt' }, 'Oberpunkt angelegt.')) {
              const felder = ort.querySelectorAll('.ob-zeile input');
              const letztes = felder[felder.length - 1];
              if (letztes) { letztes.focus(); letztes.select(); }
            }
          } }, '+ Oberpunkt'),
          el('button', { type: 'button', disabled: D.ist_standard, onclick: standard }, 'Standard wiederherstellen'),
          lehrkraft && vorlageSpeichern ? el('span', { class: 'rechts' }, el('button', { type: 'button', onclick: vorlageSpeichern }, 'Als Vorlage speichern')) : null));
    }

    (async () => {
      try { D = await T.api('GET', basis); zeichnen(); }
      catch (e) { T.setzen(ort, el('div', { class: 'leer', text: e.message })); }
    })();
    return ort;
  }

  // Team: Fenster ueber dem Tracking-Sheet; danach wird das Sheet neu geladen
  async function teamFenster(basis, danach) {
    let geaendert = false;
    await T.dialog({
      titel: 'Oberpunkte bearbeiten', knopf: 'Fertig',
      inhalt: karte({ basis: basis + '/phasen', lehrkraft: false, mitTitel: false, beiAenderung: () => { geaendert = true; } }),
      speichern: () => true,
    });
    if (geaendert && danach) danach();
  }

  return { karte, teamFenster };
})();
