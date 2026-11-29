/* AIHive Leadership — corporate inquiry form (email-based).
 * There is no backend on aihivehq.com: on a valid submit this opens the visitor's own email app
 * with a pre-filled message to the business contact. Nothing is stored or sent by this page.
 * The pure helpers (validate, buildMailto) are also exported for Node tests. No secrets here. */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AIHiveInquiry = api;
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  var RECIPIENT = 'rungnapa@aihivehq.com';
  var EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  var PHONE_RE = /^[0-9+()\-.\s]{6,40}$/;
  var FIELDS = ['full_name', 'company', 'email', 'phone', 'participants', 'duration', 'objectives', 'preferred_date', 'additional', 'website'];

  function today() { var d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }

  function validate(d, todayStr) {
    var t = todayStr || today();
    var errors = {};
    if (d.full_name.length < 2) errors.full_name = 1;
    if (d.company.length < 2) errors.company = 1;
    if (!EMAIL_RE.test(d.email)) errors.email = 1;
    if (d.phone && !PHONE_RE.test(d.phone)) errors.phone = 1;
    if (!d.participants) errors.participants = 1;
    if (!d.duration) errors.duration = 1;
    if (d.objectives.length < 10) errors.objectives = 1;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d.preferred_date) || d.preferred_date < t) errors.preferred_date = 1;
    if (!d.consent) errors.consent = 1;
    return errors;
  }

  function buildMailto(d, recipient) {
    var to = recipient || RECIPIENT;
    var subject = 'AIHive Leadership inquiry – ' + d.company;
    var lines = [
      'Hello AIHiveHQ team,',
      '',
      'I would like to inquire about an AIHive Leadership corporate program.',
      '',
      'Full name: ' + d.full_name,
      'Company or organization: ' + d.company,
      'Work email: ' + d.email,
      'Phone: ' + (d.phone || '-'),
      'Estimated number of participants: ' + d.participants,
      'Preferred program duration: ' + d.duration,
      'Preferred date: ' + d.preferred_date,
      '',
      'Leadership development objectives:',
      d.objectives,
      '',
      'Additional requirements:',
      d.additional || '-',
      '',
      'I agree that AIHiveHQ may use this information only to respond to my inquiry.'
    ];
    return 'mailto:' + to + '?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(lines.join('\r\n'));
  }

  var api = { RECIPIENT: RECIPIENT, validate: validate, buildMailto: buildMailto, FIELDS: FIELDS,
    open: function (url) { window.location.href = url; } };

  if (typeof document === 'undefined') return api;
  var form = document.getElementById('inquiry-form');
  if (!form) return api;
  var ok = document.getElementById('f-ok');
  var err = document.getElementById('f-err');
  var dateInput = form.querySelector('[name="preferred_date"]');
  if (dateInput) dateInput.min = today();

  function setInvalid(name, bad) {
    var el = form.querySelector('[name="' + name + '"]');
    if (!el) return;
    var f = el.closest('.field');
    if (f) f.classList.toggle('invalid', !!bad);
    el.setAttribute('aria-invalid', bad ? 'true' : 'false');
  }
  function collect() {
    var data = {};
    FIELDS.forEach(function (k) { var el = form.querySelector('[name="' + k + '"]'); data[k] = el ? el.value.trim() : ''; });
    data.consent = form.querySelector('[name="consent"]').checked;
    return data;
  }
  function show(el, html) { ok.classList.remove('show'); err.classList.remove('show'); el.innerHTML = html; el.classList.add('show'); el.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    ok.classList.remove('show'); err.classList.remove('show');
    var d = collect();
    if (d.website) return; // honeypot: ignore bots silently
    var errors = validate(d);
    ['full_name', 'company', 'email', 'phone', 'participants', 'duration', 'objectives', 'preferred_date', 'consent'].forEach(function (k) { setInvalid(k, errors[k]); });
    if (Object.keys(errors).length) {
      show(err, '<strong>Please check the highlighted fields.</strong>');
      var first = form.querySelector('[aria-invalid="true"]'); if (first) first.focus();
      return;
    }
    var url = buildMailto(d);
    show(ok, '<strong>Your email app should open with your inquiry filled in. Please press Send.</strong><br>' +
      'If nothing opens, <a id="f-mailto" href="' + url.replace(/"/g, '%22') + '">open the email again</a> or email ' +
      '<a href="mailto:' + RECIPIENT + '">' + RECIPIENT + '</a> directly.');
    api.open(url);
  });
  return api;
}));
