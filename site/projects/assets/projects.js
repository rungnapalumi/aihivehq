/* AIHive Projects — shared UI: nav, demo storage, helpers */
(function () {
  'use strict';
  var AP = window.AIHiveProjects;
  var STORE_KEY = 'aihive_projects_demo_v1';

  function readStore() {
    try {
      return JSON.parse(localStorage.getItem(STORE_KEY) || '{}');
    } catch (e) {
      return {};
    }
  }

  function writeStore(patch) {
    var cur = readStore();
    Object.keys(patch).forEach(function (k) {
      cur[k] = patch[k];
    });
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(cur));
    } catch (e) {}
    return cur;
  }

  function ensureDemoProfile() {
    var s = readStore();
    if (!s.profile) {
      var seed = AP.STUDENTS[2]; // Casey — strong AI office fit
      s.profile = JSON.parse(JSON.stringify(seed));
      writeStore({ profile: s.profile });
    }
    return s.profile;
  }

  function mountBanner() {
    if (document.querySelector('.demo-banner')) return;
    var b = document.createElement('div');
    b.className = 'demo-banner';
    b.setAttribute('role', 'status');
    b.innerHTML =
      '<strong data-i18n="demoBadge"></strong> <span data-i18n="demoBanner"></span>';
    document.body.insertBefore(b, document.body.firstChild);
  }

  function mountNav(active) {
    var nav = document.getElementById('p-nav');
    if (!nav) return;
    nav.innerHTML =
      '<div class="l-nav-inner">' +
      '<a class="l-logo" href="/">AIHiveHQ<small>Projects</small></a>' +
      '<div class="l-links">' +
      '<a href="/projects/" data-nav="home" data-i18n="navProjects"></a>' +
      '<a href="/projects/catalog/" data-nav="catalog" data-i18n="navCatalog"></a>' +
      '<a href="/projects/company/" data-nav="company" data-i18n="navCompany"></a>' +
      '<a href="/projects/student/" data-nav="student" data-i18n="navStudent"></a>' +
      '<a href="/projects/consultant/" data-nav="consultant" data-i18n="navConsultant"></a>' +
      '<a href="/projects/business/" data-nav="business" data-i18n="navBusiness"></a>' +
      '<button type="button" class="btn btn-secondary btn-sm" id="lang-toggle" aria-label="Language"></button>' +
      '</div>' +
      '<button class="l-burger" aria-label="Open menu" aria-expanded="false" aria-controls="l-mobile"><span></span><span></span><span></span></button>' +
      '</div>' +
      '<div class="l-mobile" id="l-mobile">' +
      '<a href="/projects/" data-i18n="navProjects"></a>' +
      '<a href="/projects/catalog/" data-i18n="navCatalog"></a>' +
      '<a href="/projects/company/" data-i18n="navCompany"></a>' +
      '<a href="/projects/student/" data-i18n="navStudent"></a>' +
      '<a href="/projects/consultant/" data-i18n="navConsultant"></a>' +
      '<a href="/projects/business/" data-i18n="navBusiness"></a>' +
      '</div>';
    nav.querySelectorAll('[data-nav="' + active + '"]').forEach(function (a) {
      a.setAttribute('aria-current', 'page');
    });
    var burger = nav.querySelector('.l-burger');
    var mobile = nav.querySelector('#l-mobile');
    burger.addEventListener('click', function () {
      var open = mobile.classList.toggle('open');
      burger.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.getElementById('lang-toggle').addEventListener('click', function () {
      AP.i18n.setLang(AP.i18n.getLang() === 'en' ? 'th' : 'en');
    });
  }

  function mountFooter() {
    var foot = document.getElementById('p-footer');
    if (!foot) return;
    foot.innerHTML =
      '<div class="container"><div class="row">' +
      '<div><a class="l-logo" href="/">AIHiveHQ</a> · <span data-i18n="brand"></span>' +
      '<p style="margin-top:.5rem" data-i18n="tagline"></p></div>' +
      '<div><a href="/">Home</a> · <a href="/leadership/">Leadership</a> · <a href="/projects/">Projects</a></div>' +
      '</div>' +
      '<p class="credits">Demo module · Simulated data only · Not production marketplace infrastructure</p></div>';
  }

  function statusBadge(status) {
    var map = { open: 'badge-pilot', sponsored: 'badge-sim', in_review: 'badge-soon' };
    var labels = AP.SPONSORSHIP_LABELS[status] || { en: status, th: status };
    return (
      '<span class="badge ' +
      (map[status] || 'badge-soon') +
      '">' +
      AP.i18n.localize(labels) +
      '</span>'
    );
  }

  function projectCard(p) {
    var lang = AP.i18n.getLang();
    return (
      '<article class="card project-card reveal" data-id="' +
      p.id +
      '">' +
      '<div class="project-media"><img src="' +
      p.image +
      '" alt="" width="640" height="360" loading="lazy"></div>' +
      '<div class="project-body">' +
      '<div class="card-top"><span class="pid">' +
      p.id +
      '</span>' +
      statusBadge(p.sponsorship) +
      '</div>' +
      '<h3>' +
      AP.i18n.localize(p.title) +
      '</h3>' +
      '<p>' +
      AP.i18n.localize(p.summary) +
      '</p>' +
      '<div class="meta-row"><span>' +
      p.durationWeeks +
      ' ' +
      AP.i18n.t('weeks') +
      '</span><span>' +
      AP.i18n.t('team') +
      ' ' +
      p.teamSize +
      '</span></div>' +
      '<div class="chips">' +
      p.skills
        .map(function (s) {
          return '<span class="chip">' + s + '</span>';
        })
        .join('') +
      '</div>' +
      '<div class="cta-row" style="margin-top:1rem">' +
      '<a class="btn btn-primary btn-sm" href="/projects/project/?id=' +
      p.id +
      '">' +
      AP.i18n.t('viewProject') +
      '</a>' +
      '<a class="btn btn-secondary btn-sm" href="/projects/company/?sponsor=' +
      p.id +
      '">' +
      AP.i18n.t('sponsorThis') +
      '</a>' +
      '<a class="btn btn-secondary btn-sm" href="/projects/student/?apply=' +
      p.id +
      '">' +
      AP.i18n.t('applyStudent') +
      '</a>' +
      '</div></div></article>'
    );
  }

  function filterProjects(filters) {
    return AP.PROJECTS.filter(function (p) {
      if (filters.skill && p.skills.indexOf(filters.skill) === -1) return false;
      if (filters.duration && String(p.durationWeeks) !== String(filters.duration)) return false;
      if (filters.target && p.targetKey !== filters.target) return false;
      if (filters.status && p.sponsorship !== filters.status) return false;
      return true;
    });
  }

  function allSkills() {
    var set = {};
    AP.PROJECTS.forEach(function (p) {
      p.skills.forEach(function (s) {
        set[s] = true;
      });
    });
    return Object.keys(set).sort();
  }

  function revealInit() {
    var els = document.querySelectorAll('.reveal');
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (e) {
            if (e.isIntersecting) {
              e.target.classList.add('in');
              io.unobserve(e.target);
            }
          });
        },
        { threshold: 0.12 }
      );
      els.forEach(function (el) {
        io.observe(el);
      });
    } else {
      els.forEach(function (el) {
        el.classList.add('in');
      });
    }
  }

  function boot(page) {
    mountBanner();
    mountNav(page);
    mountFooter();
    AP.i18n.applyI18n();
    revealInit();
  }

  AP.ui = {
    boot: boot,
    readStore: readStore,
    writeStore: writeStore,
    ensureDemoProfile: ensureDemoProfile,
    projectCard: projectCard,
    filterProjects: filterProjects,
    allSkills: allSkills,
    statusBadge: statusBadge,
    revealInit: revealInit,
  };
})();
