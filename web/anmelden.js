'use strict';
// Anmeldung in zwei Schritten: Kuerzel und Passwort, dann (falls eingerichtet) der Code aus der Authenticator-App
// oder ein Wiederherstellungscode. "Diesem Geraet 30 Tage vertrauen": dort reicht danach 30 Tage lang das Passwort.
(function () {
  const $ = id => document.getElementById(id);
  const form = $('anmelden'), fehler = $('fehler'), knopf = $('knopf');
  let vorgang = null;

  function schritt(zwei) {
    vorgang = zwei ? vorgang : null;
    $('schritt1').hidden = zwei;
    $('schritt2').hidden = !zwei;
    $('zurueck').hidden = !zwei;
    $('kuerzel').required = $('passwort').required = !zwei;
    $('code').required = zwei;
    knopf.textContent = zwei ? 'Bestätigen' : 'Anmelden';
    if (zwei) { $('code').value = ''; $('merken').checked = false; $('code').focus(); } else { $('passwort').value = ''; $('passwort').focus(); }
  }

  $('zurueck').addEventListener('click', () => { fehler.textContent = ''; schritt(false); });
  // Wiederherstellungscodes enthalten Buchstaben: dann die normale Tastatur
  $('code').addEventListener('input', ev => { ev.target.inputMode = /[a-z]/i.test(ev.target.value) ? 'text' : 'numeric'; });

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    fehler.textContent = '';
    knopf.disabled = true;
    try {
      if (!vorgang) {
        const r = await T.api('POST', '/api/anmelden', { kuerzel: $('kuerzel').value, passwort: $('passwort').value });
        if (r.code_noetig) { vorgang = r.vorgang; schritt(true); return; }
      } else {
        const r = await T.api('POST', '/api/anmelden/code', { vorgang, code: $('code').value, merken: $('merken').checked });
        if (r.codes_uebrig !== null && r.codes_uebrig !== undefined) {
          try { sessionStorage.setItem('trackingdrs-codes-uebrig', String(r.codes_uebrig)); } catch (e) { /* egal */ }
        }
      }
      location.href = '/lehrer';
    } catch (e) {
      fehler.textContent = e.message;
      if (vorgang && /abgelaufen/.test(e.message)) schritt(false);
    } finally {
      knopf.disabled = false;
    }
  });
})();
