(function () {
  var body = document.getElementById('itemsBody');
  var tpl = document.getElementById('emptyRow');
  var total = document.getElementById('id_items-TOTAL_FORMS');
  var supply = document.getElementById('id_supply_type');
  var customer = document.getElementById('id_customer');
  var pos = document.getElementById('id_place_of_supply');
  var issue = document.getElementById('id_issue_date');
  var due = document.getElementById('id_due_date');
  var termsQuick = document.getElementById('termsQuick');

  function n(v) { v = parseFloat(v); return isNaN(v) ? 0 : v; }
  function r2(v) { return Math.round((v + Number.EPSILON) * 100) / 100; }
  function inr(v) {
    var neg = v < 0; v = Math.abs(v);
    var s = v.toFixed(2).split('.'), w = s[0], last3 = w.slice(-3), rest = w.slice(0, -3);
    if (rest) last3 = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + last3;
    return (neg ? '−' : '') + '₹' + last3 + '.' + s[1];
  }

  // Indian number words
  var ones = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve',
    'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen'];
  var tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];
  function two(x) { return x < 20 ? ones[x] : (tens[Math.floor(x / 10)] + (x % 10 ? ' ' + ones[x % 10] : '')); }
  function three(x) { var h = Math.floor(x / 100), r = x % 100, p = []; if (h) p.push(ones[h] + ' Hundred'); if (r) p.push(two(r)); return p.join(' '); }
  function words(x) {
    if (x === 0) return 'Zero';
    var p = [], cr = Math.floor(x / 1e7); x %= 1e7;
    var lk = Math.floor(x / 1e5); x %= 1e5;
    var th = Math.floor(x / 1e3); x %= 1e3;
    if (cr) p.push(words(cr) + ' Crore'); if (lk) p.push(two(lk) + ' Lakh'); if (th) p.push(two(th) + ' Thousand'); if (x) p.push(three(x));
    return p.join(' ');
  }
  function amountWords(v) {
    var rupees = Math.floor(v), paise = Math.round((v - rupees) * 100);
    return 'Indian Rupees ' + words(rupees) + (paise ? ' and ' + two(paise) + ' Paise' : '') + ' Only';
  }

  function rows() { return Array.prototype.filter.call(body.querySelectorAll('tr.item-row'), function (r) { return !r.classList.contains('deleted'); }); }
  function field(row, name) { return row.querySelector('[name$="-' + name + '"]'); }

  function renumber() { rows().forEach(function (r, i) { r.querySelector('.row-idx').textContent = i + 1; }); }

  function recalc() {
    var sub = 0, idisc = 0, taxableItems = 0, lines = [];
    rows().forEach(function (row) {
      var q = n(field(row, 'quantity').value), rate = n(field(row, 'rate').value);
      var d = n(field(row, 'discount_percent').value), t = n(field(row, 'tax_rate').value);
      var gross = r2(q * rate), disc = r2(gross * d / 100), taxable = gross - disc, tax = r2(taxable * t / 100);
      sub += gross; idisc += disc; taxableItems += taxable;
      lines.push({ taxable: taxable, rate: t });
      row.querySelector('.line-total').textContent = inr(taxable + tax);
      row.querySelector('.line-tax').textContent = t ? ('incl. GST ' + inr(tax)) : 'No GST';
    });
    var extraEl = document.getElementById('id_discount_amount');
    var extra = Math.min(r2(n(extraEl.value)), taxableItems);
    var ratio = taxableItems ? (taxableItems - extra) / taxableItems : 1;
    var tax = r2(lines.reduce(function (a, l) { return a + l.taxable * ratio * l.rate / 100; }, 0));
    var taxable = r2(taxableItems - extra);
    var inter = supply.value === 'inter';
    var cgst = inter ? 0 : r2(tax / 2), sgst = inter ? 0 : r2(tax - cgst), igst = inter ? tax : 0;
    var raw = taxable + tax + r2(n(document.getElementById('id_shipping_charges').value));
    var roundOn = document.getElementById('id_round_off_total').checked;
    var totalV = roundOn ? Math.round(raw) : r2(raw);
    document.getElementById('sSub').textContent = inr(sub);
    document.getElementById('sItemDisc').textContent = '− ' + inr(idisc);
    document.getElementById('sTaxable').textContent = inr(taxable);
    document.getElementById('sCgst').textContent = inr(cgst);
    document.getElementById('sSgst').textContent = inr(sgst);
    document.getElementById('sIgst').textContent = inr(igst);
    document.getElementById('sRound').textContent = inr(roundOn ? r2(totalV - raw) : 0);
    document.getElementById('sTotal').textContent = inr(totalV);
    document.getElementById('sWords').textContent = amountWords(totalV);
    document.querySelectorAll('.intra-only').forEach(function (e) { e.style.display = inter ? 'none' : ''; });
    document.querySelectorAll('.inter-only').forEach(function (e) { e.style.display = inter ? '' : 'none'; });
  }

  function addRow() {
    var idx = parseInt(total.value, 10);
    var html = tpl.innerHTML.replace(/__prefix__/g, idx);
    var tmp = document.createElement('tbody'); tmp.innerHTML = html.trim();
    var row = tmp.firstElementChild;
    body.appendChild(row);
    total.value = idx + 1;
    renumber(); window.sdIcons && window.sdIcons(); recalc();
    var d = field(row, 'description'); d && d.focus();
  }

  document.getElementById('addRow').addEventListener('click', addRow);
  body.addEventListener('click', function (e) {
    var b = e.target.closest('.del-row'); if (!b) return;
    var row = b.closest('tr');
    if (rows().length <= 1) { // keep at least one line: just clear it
      row.querySelectorAll('input[type=text],input[type=number]').forEach(function (i) { if (!/quantity/.test(i.name)) i.value = ''; });
      recalc(); return;
    }
    var del = field(row, 'DELETE'); if (del) del.checked = true;
    row.classList.add('deleted'); renumber(); recalc();
  });
  document.getElementById('invoiceForm').addEventListener('input', function (e) { if (e.target.matches('[data-calc], #id_round_off_total')) recalc(); });
  document.getElementById('invoiceForm').addEventListener('change', recalc);

  // place of supply / GST type
  function supplyHint() {
    var hint = document.getElementById('supplyHint');
    hint.textContent = (pos.value && pos.value !== window.SD_COMPANY_STATE)
      ? 'Customer is in a different state → IGST applies.'
      : 'Customer is in the same state → CGST + SGST apply.';
  }
  function syncSupply() {
    if (pos.value) supply.value = (pos.value === window.SD_COMPANY_STATE) ? 'intra' : 'inter';
    supplyHint(); recalc();
  }
  customer.addEventListener('change', function () {
    var st = window.SD_CUSTOMER_STATES[customer.value];
    if (st) { pos.value = st; syncSupply(); }
  });
  pos.addEventListener('change', syncSupply);

  // payment terms quick-pick
  function addDays(dateStr, days) { var d = new Date(dateStr + 'T00:00:00'); d.setDate(d.getDate() + days);
    function p(x) { return (x < 10 ? '0' : '') + x; }
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); }
  termsQuick.addEventListener('change', function () { if (termsQuick.value !== '' && issue.value) due.value = addDays(issue.value, parseInt(termsQuick.value, 10)); });
  issue.addEventListener('change', function () { if (termsQuick.value !== '' && issue.value) due.value = addDays(issue.value, parseInt(termsQuick.value, 10)); });

  if (!pos.value && customer.value && window.SD_CUSTOMER_STATES[customer.value]) pos.value = window.SD_CUSTOMER_STATES[customer.value];
  supplyHint(); renumber(); recalc();
})();
