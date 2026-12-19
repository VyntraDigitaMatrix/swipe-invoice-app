(function () {
  function icons() { if (window.lucide) window.lucide.createIcons(); }
  window.sdIcons = icons;
  icons();

  // profile dropdown
  var pb = document.getElementById('profileBtn'), pm = document.getElementById('profileMenu');
  if (pb && pm) {
    pb.addEventListener('click', function (e) { e.stopPropagation(); pm.classList.toggle('open'); });
    document.addEventListener('click', function (e) { if (!pm.contains(e.target)) pm.classList.remove('open'); });
  }

  // mobile sidebar drawer
  var burger = document.getElementById('burger'), side = document.getElementById('sideWrap'), back = document.getElementById('sideBackdrop');
  function closeSide() { side && side.classList.remove('open'); back && back.classList.remove('open'); document.body.style.overflow = ''; }
  if (burger && side) {
    burger.addEventListener('click', function () { side.classList.add('open'); back.classList.add('open'); document.body.style.overflow = 'hidden'; });
    back.addEventListener('click', closeSide);
  }

  // modals
  document.querySelectorAll('[data-modal]').forEach(function (btn) {
    btn.addEventListener('click', function () { document.getElementById(btn.dataset.modal).classList.add('open'); });
  });
  document.querySelectorAll('.modal-back').forEach(function (m) {
    m.addEventListener('click', function (e) { if (e.target === m || e.target.closest('[data-close]')) m.classList.remove('open'); });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { document.querySelectorAll('.modal-back.open').forEach(function (m) { m.classList.remove('open'); }); closeSide(); }
  });

  // confirm-before-submit forms: <form data-confirm="text" data-confirm-title="...">
  var cm = document.getElementById('confirmModal'), pending = null;
  document.querySelectorAll('form[data-confirm]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      if (f.dataset.confirmed) return;
      e.preventDefault();
      pending = f;
      document.getElementById('confirmTitle').textContent = f.dataset.confirmTitle || 'Are you sure?';
      document.getElementById('confirmText').textContent = f.dataset.confirm;
      cm.classList.add('open');
    });
  });
  var go = document.getElementById('confirmGo');
  if (go) go.addEventListener('click', function () {
    if (pending) { pending.dataset.confirmed = '1'; cm.classList.remove('open'); pending.submit(); }
  });

  // clickable table rows
  document.querySelectorAll('tr[data-href]').forEach(function (tr) {
    tr.classList.add('row-link');
    tr.addEventListener('click', function (e) { if (!e.target.closest('a,button,form,input')) window.location = tr.dataset.href; });
  });

  // fit the A4 invoice/receipt sheet into its panel on smaller screens
  function fitPapers() {
    document.querySelectorAll('.paper-shell').forEach(function (shell) {
      var paper = shell.querySelector('.paper'); if (!paper) return;
      paper.style.zoom = 1;
      var cs = getComputedStyle(shell);
      var avail = shell.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      var z = Math.min(1, avail / paper.offsetWidth);
      paper.style.zoom = z < 1 ? z.toFixed(3) : '';
    });
  }
  fitPapers(); window.addEventListener('resize', fitPapers);

  // auto-print (print/PDF links)
  if (document.body.dataset.autoprint === '1') setTimeout(function () { window.print(); }, 400);
})();
