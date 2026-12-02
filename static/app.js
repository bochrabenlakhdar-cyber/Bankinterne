(() => {
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const num = v => parseFloat(String(v).replace(/\s/g, '').replace(',', '.'));

// 1. Filtre instantané des tableaux (input[data-filter="#table"], compteur optionnel data-count)
$$('input[data-filter]').forEach(i => {
  const rows = $$(i.dataset.filter + ' tbody tr'), c = i.dataset.count && $('#' + i.dataset.count);
  i.addEventListener('input', () => { const v = i.value.toLowerCase().trim(); let n = 0;
    rows.forEach(r => { const ok = r.textContent.toLowerCase().includes(v); r.hidden = !ok; n += ok; }); if (c) c.textContent = n; });
});

// 2. Tri par colonne (table.sortable)
$$('table.sortable').forEach(t => $$('th', t).forEach((th, ci) => {
  th.tabIndex = 0; th.setAttribute('role', 'button');
  const go = () => { const asc = th.dataset.dir !== 'asc', tb = $('tbody', t);
    $$('th', t).forEach(x => delete x.dataset.dir); th.dataset.dir = asc ? 'asc' : 'desc';
    const key = tr => { const td = tr.children[ci]; if (!td) return ''; const tx = td.textContent.trim();
      return td.classList.contains('num') ? num(tx.replace(/[^\d,.\-\s]/g, '')) || 0 : tx.toLowerCase(); };
    [...tb.rows].sort((a, b) => { const x = key(a), y = key(b); return (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1); }).forEach(r => tb.append(r)); };
  th.onclick = go; th.onkeydown = e => { if (e.key === 'Enter') go(); };
}));

// 3. Filtres envoyés automatiquement (form[data-auto])
$$('form[data-auto]').forEach(f => { let tm;
  $$('select', f).forEach(s => s.addEventListener('change', () => f.requestSubmit()));
  $$('input:not([type=hidden])', f).forEach(i => i.addEventListener('input', () => { clearTimeout(tm); tm = setTimeout(() => f.requestSubmit(), 450); })); });

// 4. Confirmation avant action sensible (form[data-confirm])
$$('form[data-confirm]').forEach(f => f.addEventListener('submit', e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));

// 5. Simulation en direct d'une opération
const form = $('#op-form');
if (form) {
  const R = JSON.parse(form.dataset.rates), sel = $('#cpt'), ty = $('#optype'), mt = $('#montant'), go = $('#go'), pv = $('#preview');
  const fmt = (v, d) => v.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' ' + d;
  const upd = () => {
    const o = sel.selectedOptions[0]; pv.className = 'preview'; go.disabled = true;
    if (!o || !o.value) { pv.textContent = 'Choisissez un compte pour voir son solde et son plafond.'; return; }
    const d = o.dataset.devise, solde = +o.dataset.solde, pl = +o.dataset.plafond, m = num(mt.value), t = ty.value, lines = [`Solde actuel : ${fmt(solde, d)} · plafond de retrait : ${fmt(pl, d)}`];
    if (!(m > 0)) { pv.textContent = lines[0]; return; }
    const da = m * R[d], sortie = t !== 'DEPOT', comm = (t === 'RETRAIT' && da > +form.dataset.sc) ? Math.round(m * +form.dataset.tc * 100) / 100 : 0;
    let bad = false;
    if (sortie && m > pl) { bad = true; lines.push('Plafond de retrait dépassé.'); }
    else if (sortie && m + comm > solde) { bad = true; lines.push('Solde insuffisant.'); }
    else { if (comm) lines.push('Commission : ' + fmt(comm, d));
      lines.push(da > +form.dataset.seuil ? 'Validation d\'un manager requise : le solde ne change qu\'après approbation.' : 'Solde après opération : ' + fmt(sortie ? solde - m - comm : solde + m, d)); }
    pv.replaceChildren(...lines.map(x => Object.assign(document.createElement('div'), { textContent: x })));
    pv.classList.add(bad ? 'bad' : 'ok'); go.disabled = bad;
  };
  [sel, ty, mt].forEach(e => e.addEventListener('input', upd)); upd();
}

// 6. Compteur d'opérations à valider, mis à jour toutes les 20 s
const pill = $('#pill');
if (pill) { const tick = () => fetch('/api/attente').then(r => r.ok ? r.json() : null).then(j => { if (!j) return;
    pill.textContent = j.n || ''; pill.hidden = !j.n; const s = $('#stat-attente'); if (s) s.textContent = j.n; }).catch(() => {});
  tick(); setInterval(tick, 20000); }

// 7. Raccourci « / » pour la recherche, fermeture des notifications au clic
document.addEventListener('keydown', e => { const i = $('input[data-filter], form[data-auto] input[name=q]');
  if (e.key === '/' && i && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); i.focus(); } });
$$('.toast').forEach(t => t.addEventListener('click', () => t.remove()));
})();
