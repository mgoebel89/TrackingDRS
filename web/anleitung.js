// Anleitung fuer Teams (/anleitung) und Lehrkraefte (/anleitung/lehrkraft): Anzeige-Einstellungen, Vorlesen mit der
// Stimme des Geraets, rote Punkte auf den Bildschirmfotos (aus data-x/data-y der Erklaerungen), Inhaltsverzeichnis.
// "In der Software oeffnen" fuehrt in den Reiter des eigenen Teams, wenn die Anleitung aus der Team-Ansicht geoeffnet
// wurde (team.js merkt sich den Team-Link fuer diesen Browser-Tab); sonst sind diese Knoepfe ausgeblendet.
'use strict';
(() => {
  const wurzel = document.documentElement;
  const SPEICHER = 'anleitung-anzeige';
  const vorgabe = { groesse: '1', abstand: 'normal', kontrast: 'normal', schrift: 'normal', tempo: '1' };
  const wahl = Object.assign({}, vorgabe);
  try { Object.assign(wahl, JSON.parse(localStorage.getItem(SPEICHER) || '{}')); } catch (e) { /* ohne Speicher */ }

  function anwenden() {
    wurzel.dataset.groesse = wahl.groesse;
    wurzel.dataset.abstand = wahl.abstand;
    wurzel.dataset.kontrast = wahl.kontrast;
    wurzel.dataset.schrift = wahl.schrift;
    document.querySelectorAll('.gruppe[data-einstellung]').forEach(g => {
      g.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.wert === wahl[g.dataset.einstellung])));
    });
  }
  document.querySelectorAll('.gruppe[data-einstellung]').forEach(g => g.addEventListener('click', ev => {
    const b = ev.target.closest('button');
    if (!b) return;
    wahl[g.dataset.einstellung] = b.dataset.wert;
    anwenden();
    try { localStorage.setItem(SPEICHER, JSON.stringify(wahl)); } catch (e) { /* ohne Speicher */ }
  }));
  anwenden();

  const anzeigeKnopf = document.getElementById('anzeige-knopf'), anzeige = document.getElementById('anzeige');
  anzeigeKnopf.addEventListener('click', () => {
    anzeige.hidden = !anzeige.hidden;
    anzeigeKnopf.setAttribute('aria-expanded', String(!anzeige.hidden));
  });

  // Inhaltsverzeichnis am Handy zugeklappt
  const klapp = document.getElementById('inhalt-klapp');
  const schmal = () => window.matchMedia('(max-width: 900px)').matches;
  if (klapp && schmal()) {
    klapp.open = false;   // danach steht der Inhalt weiter oben: das Sprungziel aus der Adresse noch einmal ansteuern
    const ziel = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (ziel) ziel.scrollIntoView();
  }
  if (klapp) klapp.addEventListener('click', ev => { if (ev.target.closest('a') && schmal()) klapp.open = false; });

  // Meldung unten
  const meldung = document.getElementById('meldung');
  let meldungUhr = null;
  function melden(text) {
    meldung.textContent = text; meldung.hidden = false;
    clearTimeout(meldungUhr); meldungUhr = setTimeout(() => { meldung.hidden = true; }, 4200);
  }

  // "In der Software oeffnen": nur mit dem Team-Link dieses Browser-Tabs
  let team = null;
  try { team = sessionStorage.getItem('trackingdrs-team'); } catch (e) { /* ohne Speicher */ }
  if (team && !/^\/t\/[A-Za-z0-9_-]{20,64}$/.test(team)) team = null;
  document.querySelectorAll('.oeffnen').forEach(b => {
    if (b.dataset.lehrer) { b.addEventListener('click', () => { location.href = '/lehrer#' + b.dataset.lehrer; }); return; }
    if (!team) { b.hidden = true; return; }
    b.addEventListener('click', () => { location.href = team + '#' + b.dataset.reiter; });
  });
  const zurueck = document.getElementById('zurueck');
  if (zurueck && team) { zurueck.href = team; zurueck.hidden = false; }

  // Rote Punkte: aus den Erklaerungen unter dem Bild (data-x, data-y in Prozent) auf das Bild setzen
  document.querySelectorAll('ol.erklaerung[data-bild]').forEach(ol => {
    const bild = document.querySelector('.bild[data-bild="' + ol.dataset.bild + '"]');
    if (!bild) return;
    ol.querySelectorAll('li[data-nr]').forEach(li => {
      if (!li.dataset.x) return;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'punkt';
      b.dataset.nr = li.dataset.nr;
      b.style.setProperty('--x', li.dataset.x + '%');
      b.style.setProperty('--y', li.dataset.y + '%');
      b.textContent = li.dataset.nr;
      const titel = li.querySelector('b');
      b.setAttribute('aria-label', 'Punkt ' + li.dataset.nr + (titel ? ': ' + titel.textContent : ''));
      bild.appendChild(b);
    });
  });
  function aktivieren(name, nr, quelle) {
    document.querySelectorAll('[data-bild="' + name + '"] .punkt, ol[data-bild="' + name + '"] li').forEach(e =>
      e.classList.toggle('aktiv', e.dataset.nr === nr));
    if (quelle === 'punkt') {
      const li = document.querySelector('ol[data-bild="' + name + '"] li[data-nr="' + nr + '"]');
      if (li) li.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  }
  document.querySelectorAll('.bild[data-bild]').forEach(bild => bild.addEventListener('click', ev => {
    const p = ev.target.closest('.punkt');
    if (p) aktivieren(bild.dataset.bild, p.dataset.nr, 'punkt');
  }));
  document.querySelectorAll('ol.erklaerung').forEach(ol => {
    ol.querySelectorAll('li').forEach(li => li.addEventListener('click', ev => { if (!ev.target.closest('a')) aktivieren(ol.dataset.bild, li.dataset.nr, 'liste'); }));
  });

  // Vorlesen mit der Stimme des Geraets (Windows, iPad, Handy), satzweise, damit lange Abschnitte nicht abbrechen
  const sprache = window.speechSynthesis;
  let aktiverKnopf = null;
  function stimme() {
    const alle = sprache ? sprache.getVoices() : [];
    return alle.find(v => /^de(-|_)DE/i.test(v.lang) && /natural|online/i.test(v.name)) || alle.find(v => /^de/i.test(v.lang)) || null;
  }
  function knopfZustand(knopf, laeuft) {
    if (!knopf) return;
    knopf.setAttribute('aria-pressed', String(laeuft));
    const t = knopf.querySelector('span'), s = knopf.querySelector('use');
    if (t) t.textContent = laeuft ? 'Stopp' : 'Vorlesen';
    if (s) s.setAttribute('href', laeuft ? '#i-stopp' : '#i-laut');
  }
  function stoppen() { if (sprache) sprache.cancel(); knopfZustand(aktiverKnopf, false); aktiverKnopf = null; }
  function sprechen(text, knopf) {
    if (!sprache) { melden('Dieses Gerät kann nicht vorlesen. Probier einen anderen Browser.'); return; }
    stoppen();
    const teile = text.replace(/\s+/g, ' ').match(/[^.!?…]+[.!?…]?/g) || [];
    if (!teile.length) return;
    aktiverKnopf = knopf; knopfZustand(knopf, true);
    teile.forEach((satz, i) => {
      const u = new SpeechSynthesisUtterance(satz.trim());
      u.lang = 'de-DE'; u.rate = Number(wahl.tempo) || 1;
      const v = stimme(); if (v) u.voice = v;
      if (i === teile.length - 1) u.onend = () => { if (aktiverKnopf === knopf) { knopfZustand(knopf, false); aktiverKnopf = null; } };
      sprache.speak(u);
    });
  }
  function textVon(abschnitt) {
    const teile = [];
    abschnitt.querySelectorAll('h1, h2, h3, p, li, dt, dd, th, td, figcaption').forEach(e => {
      if (e.closest('.vorlesen, .oeffnen, .punkt, .versteckt, [hidden]')) return;
      if (e.matches('li') && e.querySelector('p, li')) return;   // nur die innersten Texte
      if (e.matches('td, th') && e.closest('thead')) return;
      let t = e.textContent.trim();
      const b = e.matches('ol.erklaerung li') ? e.querySelector('b') : null;
      if (b) t = 'Punkt ' + e.dataset.nr + ': ' + b.textContent + '. ' + t.slice(t.indexOf(b.textContent) + b.textContent.length).trim();
      if (t && !/[.!?:…]$/.test(t)) t += '.';
      if (t) teile.push(t);
    });
    return teile.join(' ');
  }
  document.querySelectorAll('.vorlesen').forEach(knopf => knopf.addEventListener('click', () => {
    if (aktiverKnopf === knopf) { stoppen(); return; }
    sprechen(textVon(document.getElementById(knopf.dataset.ziel)), knopf);
  }));
  document.getElementById('markiert-vorlesen').addEventListener('click', () => {
    const t = String(window.getSelection ? window.getSelection() : '').trim();
    if (!t) { melden('Markiere zuerst einen Text. Dann noch einmal tippen.'); return; }
    sprechen(t, null);
  });
  if (sprache && sprache.onvoiceschanged !== undefined) sprache.onvoiceschanged = () => {};   // Stimmen laden

  // Aktuellen Abschnitt im Inhaltsverzeichnis markieren
  const links = [...document.querySelectorAll('nav.inhalt a')];
  if ('IntersectionObserver' in window) {
    const beobachter = new IntersectionObserver(eintraege => {
      eintraege.forEach(e => {
        if (!e.isIntersecting) return;
        links.forEach(a => a.setAttribute('aria-current', String(a.getAttribute('href') === '#' + e.target.id)));
      });
    }, { rootMargin: '-30% 0px -60% 0px' });
    document.querySelectorAll('main > section').forEach(s => beobachter.observe(s));
  }
})();
