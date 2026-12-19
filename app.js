/* Open Labs Atlas — map, filters and mini maps. No innerHTML with data; everything via textContent. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var TYPES = { startup: 'Independent company', nonprofit: 'Nonprofit', collective: 'Community collective', institute: 'Institute', academic: 'Academic lab', corporate: 'Large company' };

  function el(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function h(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function ll(l) { return [l.mlon != null ? l.mlon : l.lon, l.mlat != null ? l.mlat : l.lat]; }
  function monogram(name) { var p = (name.match(/[A-Za-z0-9]+/g) || ['?']); return p.length === 1 ? p[0].slice(0, 2).toUpperCase() : (p[0][0] + p[1][0]).toUpperCase(); }
  function hueOf(name) { var s = 0; for (var i = 0; i < name.length; i++) s += name.charCodeAt(i); return s % 40 + 28; }
  function logoNode(l, cls) {
    var s = h('span', 'logo ' + (cls || ''));
    if (l.logo) { var im = new Image(); im.alt = ''; im.src = '/assets/logos/' + l.id + '.png'; s.appendChild(im); }
    else { s.classList.add('mono'); s.style.setProperty('--h', hueOf(l.name)); s.textContent = monogram(l.name); }
    return s;
  }

  var sc = document.querySelector('script[data-labs-v]');
  var dv = sc && sc.getAttribute('data-labs-v');
  Promise.all([
    fetch('/data/labs.json' + (dv ? '?v=' + encodeURIComponent(dv) : '')).then(function (r) { return r.json(); }),
    fetch('/assets/vendor/countries-110m.json').then(function (r) { return r.json(); })
  ]).then(function (res) {
    var labs = res[0].labs;
    var world = res[1];
    var land = topojson.feature(world, world.objects.land);
    var borders = topojson.mesh(world, world.objects.countries, function (a, b) { return a !== b; });
    var root = document.querySelector('[data-lab-page]');
    if (root) { tocSpy(); return miniMap(labs, land, borders, root.getAttribute('data-lab-page')); }
    if (document.getElementById('map')) bigMap(labs, land, borders);
  }).catch(function (e) { console.error('atlas failed', e); });


  /* ---------- people index: search, group filter and paging ---------- */
  (function () {
    var grid = document.getElementById('pgrid');
    if (!grid) return;
    var cards = Array.prototype.slice.call(grid.querySelectorAll('.pcard'));
    var q = document.getElementById('pq'), btns = document.querySelectorAll('[data-pk]'), count = document.getElementById('pcount'), more = document.getElementById('pmore');
    var st = { q: '', k: 'all' }, PAGE = 60, shown = PAGE, matches = [];
    function render() {
      matches.forEach(function (c, i) { c.hidden = i >= shown; });
      more.hidden = matches.length <= shown;
    }
    function apply() {
      var t = st.q.trim().toLowerCase();
      matches = [];
      cards.forEach(function (c) {
        var ok = (st.k === 'all' || c.dataset.kind === st.k) && (!t || c.dataset.search.indexOf(t) > -1);
        if (ok) matches.push(c); else c.hidden = true;
      });
      shown = PAGE;
      count.textContent = matches.length + (matches.length === 1 ? ' person' : ' people');
      document.getElementById('pempty').hidden = matches.length !== 0;
      render();
    }
    q.addEventListener('input', function () { st.q = q.value; apply(); });
    btns.forEach(function (b) { b.addEventListener('click', function () { st.k = b.dataset.pk; btns.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); apply(); }); });
    more.addEventListener('click', function () { shown += PAGE; render(); });
    apply();
  })();

  /* ---------- relative dates: computed in the browser so they never go stale ---------- */
  (function () {
    var nodes = document.querySelectorAll('[data-ago]');
    if (!nodes.length) return;
    var now = Date.now();
    nodes.forEach(function (n) {
      var t = Date.parse(n.getAttribute('data-ago')); if (isNaN(t)) return;
      var d = Math.floor((now - t) / 86400000), s;
      if (d <= 0) s = 'today'; else if (d === 1) s = 'yesterday'; else if (d < 30) s = d + ' days ago';
      else if (d < 60) s = '1 month ago'; else if (d < 365) s = Math.floor(d / 30) + ' months ago';
      else { var y = Math.floor(d / 365); s = y + ' year' + (y > 1 ? 's' : '') + ' ago'; }
      n.textContent = n.hasAttribute('data-cap') ? s.charAt(0).toUpperCase() + s.slice(1) : s;
    });
  })();

  /* ---------- lab page: highlight current section in the contents list ---------- */
  function tocSpy() {
    var links = Array.prototype.slice.call(document.querySelectorAll('.toc a'));
    if (!links.length || !('IntersectionObserver' in window)) return;
    var map = {};
    links.forEach(function (a) { map[a.getAttribute('href').slice(1)] = a; });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { links.forEach(function (a) { a.classList.remove('on'); }); var a = map[e.target.id]; if (a) a.classList.add('on'); }
      });
    }, { rootMargin: '-20% 0px -65% 0px' });
    Object.keys(map).forEach(function (id) { var s = document.getElementById(id); if (s) io.observe(s); });
  }

  /* ---------- lab page mini map ---------- */
  function miniMap(labs, land, borders, id) {
    var host = document.getElementById('mini');
    var lab = labs.find(function (l) { return l.id === id; });
    if (!host || !lab) return;
    var w = 400, hgt = 250;
    var svg = el('svg', { viewBox: '0 0 ' + w + ' ' + hgt, role: 'img', 'aria-label': 'Location of ' + lab.name }, host);
    var proj = d3.geoMercator().center(ll(lab)).scale(w * 1.1).translate([w / 2, hgt / 2]);
    var path = d3.geoPath(proj);
    el('path', { d: path(land), fill: '#efe6d2' }, svg);
    el('path', { d: path(borders), fill: 'none', stroke: '#fdfaf3', 'stroke-width': 0.8 }, svg);
    labs.forEach(function (l) {
      if (l.id === id) return;
      var p = proj(ll(l));
      if (!p || p[0] < 0 || p[0] > w || p[1] < 0 || p[1] > hgt) return;
      var a = el('a', { href: '/labs/' + l.id + '/' }, svg);
      el('circle', { cx: p[0], cy: p[1], r: 4, fill: '#c79a3f', stroke: '#fffaf0', 'stroke-width': 1, opacity: 0.8 }, a).appendChild(Object.assign(el('title', {}), { textContent: l.name }));
    });
    var c = proj(ll(lab));
    el('circle', { cx: c[0], cy: c[1], r: 16, fill: 'rgba(246,196,83,.35)' }, svg);
    el('circle', { cx: c[0], cy: c[1], r: 7, fill: '#9a7a48', stroke: '#fffaf0', 'stroke-width': 2 }, svg);
  }

  /* ---------- big map ---------- */
  function bigMap(labs, land, borders) {
    var host = document.getElementById('map');
    var tip = document.getElementById('tip');
    var isTouch = window.matchMedia('(max-width: 760px), (pointer: coarse)').matches, selectedLab = null;
    var peek = document.getElementById('peek');
    var full = host.hasAttribute('data-full'), free = host.hasAttribute('data-free-zoom');
    var width = 1000, height = 540;
    if (full) height = Math.max(300, Math.round(1000 * host.clientHeight / Math.max(1, host.clientWidth)));
    var svg = el('svg', { viewBox: '0 0 ' + width + ' ' + height, preserveAspectRatio: 'xMidYMid meet', role: 'img', 'aria-label': 'World map of independent open source AI labs' }, host);
    var g = el('g', {}, svg);
    var proj = d3.geoNaturalEarth1().fitExtent([[8, 8], [width - 8, height - 8]], { type: 'Sphere' });
    var path = d3.geoPath(proj);
    el('path', { d: path({ type: 'Sphere' }), class: 'sea' }, g);
    el('path', { d: path(d3.geoGraticule10()), class: 'graticule' }, g);
    el('path', { d: path(land), class: 'land' }, g);
    el('path', { d: path(borders), class: 'borders' }, g);

    var defs = el('defs', {}, svg);
    var clip = el('clipPath', { id: 'lgclip', clipPathUnits: 'objectBoundingBox' }, defs);
    el('circle', { cx: 0.5, cy: 0.5, r: 0.5 }, clip);
    var pinLayer = el('g', {}, g);
    var pins = {};
    var visibleSet = null;
    labs.forEach(function (l, i) {
      var p = proj(ll(l));
      if (!p) return;
      var pin = el('g', { class: 'pin t-' + l.type, transform: 'translate(' + p[0] + ',' + p[1] + ')', tabindex: 0, role: 'link', 'aria-label': l.name + ', ' + l.city + ', ' + l.country }, pinLayer);
      var inner = el('g', { class: 'inner' }, pin);
      el('circle', { class: 'halo', r: 11 }, inner);
      el('circle', { class: 'dot', r: 4.2 }, inner);
      var lg = el('g', { class: 'lg' }, pin);
      el('circle', { class: 'lg-ring', r: 12.5 }, lg);
      var hasLogo = !!l.logo, im = null;
      if (hasLogo) { im = el('image', { x: -10, y: -10, width: 20, height: 20, 'clip-path': 'url(#lgclip)', preserveAspectRatio: 'xMidYMid meet' }, lg); }
      else { var tx = el('text', { class: 'lg-mono', 'text-anchor': 'middle', dy: '0.36em' }, lg); tx.textContent = monogram(l.name); }
      pin.addEventListener('mouseenter', function () { if (!flying) showTip(l, p); });
      pin.addEventListener('mouseleave', hideTip);
      pin.addEventListener('focus', function () { if (!flying && pin.matches(':focus-visible')) showTip(l, p); });
      pin.addEventListener('blur', hideTip);
      pin.addEventListener('click', function (e) { e.stopPropagation(); select(l.id, true); });
      pin.addEventListener('keydown', function (e) { if (e.key === 'Enter') select(l.id, true); });
      pins[l.id] = { node: pin, inner: inner, lg: lg, img: im, p: p, lab: l, loaded: false };
    });

    var k = 1, tf = d3.zoomIdentity, flying = false, flyT = null, logosOn = false, peekUrl = null, selectedAt = 0;
    function loadLogos() {
      for (var id in pins) { var o = pins[id]; if (o.img && !o.loaded) { o.loaded = true; o.img.setAttribute('href', '/assets/logos/' + id + '.png'); } }
    }
    var hintEl = document.getElementById('hint'), hintT = null;
    function hint() { if (!hintEl) return; hintEl.classList.add('show'); clearTimeout(hintT); hintT = setTimeout(function () { hintEl.classList.remove('show'); }, 1400); }
    var zoom = d3.zoom().filter(function (ev) {
      if (ev.type === 'wheel') { if (free || ev.ctrlKey || ev.metaKey) return true; hint(); return false; }
      if (ev.type && ev.type.indexOf('touch') === 0) return free || (ev.touches && ev.touches.length >= 2);
      return !ev.button;
    }).clickDistance(8).scaleExtent([1, 1200]).translateExtent([[-40, -40], [width + 40, height + 40]]).on('zoom', function (ev) {
      tf = ev.transform; k = tf.k;
      g.setAttribute('transform', tf.toString());
      var s = 1 / Math.sqrt(k);
      for (var id in pins) pins[id].inner.setAttribute('transform', 'scale(' + s + ')');
      var on = k >= 3;
      if (on !== logosOn) { logosOn = on; host.classList.toggle('logos', on); if (on) loadLogos(); }
      if (on) { var ls = 'scale(' + (1 / k) + ')'; for (var j in pins) pins[j].lg.setAttribute('transform', ls); }
      hideTip();
    });
    d3.select(svg).call(zoom).on('dblclick.zoom', null);
    svg.addEventListener('click', function () { if (Date.now() - selectedAt < 600) return; closePeek(); });
    ['click', 'mousedown', 'touchstart', 'pointerdown', 'wheel'].forEach(function (evt) { peek.addEventListener(evt, function (e) { e.stopPropagation(); }, { passive: true }); });
    peek.addEventListener('click', function (e) { if (!e.target.closest('a, button') && peekUrl) location.href = peekUrl; });

    function px(p) { return tf.apply(p); }
    function showTip(l, p) {
      var q = px(p);
      var pt = svg.createSVGPoint(); pt.x = q[0]; pt.y = q[1];
      var sc = pt.matrixTransform(svg.getScreenCTM()), hr = host.getBoundingClientRect();
      q = [sc.x - hr.left, sc.y - hr.top];
      tip.textContent = '';
      var tb = h('div', 'tip-text'); tb.appendChild(h('b', null, l.name)); tb.appendChild(h('span', null, l.city + ', ' + l.country));
      tip.appendChild(logoNode(l, 'xs')); tip.appendChild(tb);
      tip.setAttribute('href', '/labs/' + l.id + '/');
      tip.classList.toggle('below', q[1] < 90);
      tip.style.left = Math.max(70, Math.min(host.clientWidth - 70, q[0])) + 'px'; tip.style.top = q[1] + 'px';
      tip.classList.add('show');
    }
    function hideTip() { tip.classList.remove('show'); }

    function closePeek() { selectedLab = null; hideTip(); peek.classList.remove('show'); for (var id in pins) pins[id].node.classList.remove('on'); }
    function select(id, fly) {
      var o = pins[id]; if (!o) return;
      var l = o.lab;
      for (var i in pins) pins[i].node.classList.toggle('on', i === id);
      pinLayer.appendChild(o.node);
      peek.textContent = '';
      var x = h('button', 'x', '×'); x.setAttribute('aria-label', 'Close'); x.addEventListener('click', closePeek);
      var eye = h('div', 'loc'); var bd = h('span', 'badge ' + l.type); eye.appendChild(bd); eye.appendChild(document.createTextNode((TYPES[l.type] || l.type) + ' · ' + l.city + ', ' + l.country));
      eye.style.cssText = 'font-size:12.5px;color:#958c80;letter-spacing:.04em';
      var t = h('h3', null, l.name); var p = h('p', null, l.tagline || l.summary);
      var head = h('a', 'peek-head'); head.href = '/labs/' + l.id + '/'; var col = h('div', 'peek-col'); col.appendChild(eye); col.appendChild(t);
      head.appendChild(logoNode(l, 'md')); head.appendChild(col);
      var row = h('div', 'row');
      var a1 = h('a', 'btn small', 'Open lab page'); a1.href = '/labs/' + l.id + '/';
      var a2 = h('a', 'btn small ghost', 'Website'); a2.href = l.website; a2.target = '_blank'; a2.rel = 'noopener';
      row.appendChild(a1); if (l.website) row.appendChild(a2);
      [x, head, p, row].forEach(function (n) { peek.appendChild(n); });
      peek.classList.add('show');
      peekUrl = '/labs/' + l.id + '/'; selectedAt = Date.now(); selectedLab = l;
      hideTip();
      if (fly) flyTo(o.p, Math.max(k, spreadScale(o)));
      var card = document.querySelector('.card[data-id="' + id + '"]');
      if (card) card.classList.add('flash');
    }
    /* zoom level at which the nearest neighbouring pin is about 38px away */
    function spreadScale(o) {
      var dmin = Infinity;
      for (var id in pins) { var q2 = pins[id]; if (q2 === o) continue; var dx = q2.p[0] - o.p[0], dy = q2.p[1] - o.p[1], d = Math.sqrt(dx * dx + dy * dy); if (d > 1e-6 && d < dmin) dmin = d; }
      var ppu = host.clientWidth / width;
      return Math.min(260, Math.max(5, 38 / (dmin * ppu)));
    }
    function flyTo(p, scale) {
      var cy = height / 2;
      var t = d3.zoomIdentity.translate(width / 2, cy).scale(scale).translate(-p[0], -p[1]);
      flying = true; hideTip(); host.classList.add('flying');
      clearTimeout(flyT); flyT = setTimeout(function () {
        flying = false; host.classList.remove('flying');
        if (isTouch && selectedLab && pins[selectedLab.id] && peek.classList.contains('show')) showTip(selectedLab, pins[selectedLab.id].p);
      }, 960);
      d3.select(svg).transition().duration(900).ease(d3.easeCubicInOut).call(zoom.transform, t);
    }
    function reset() { closePeek(); d3.select(svg).transition().duration(700).call(zoom.transform, d3.zoomIdentity); }
    document.getElementById('zin').addEventListener('click', function () { d3.select(svg).transition().duration(300).call(zoom.scaleBy, 1.8); });
    document.getElementById('zout').addEventListener('click', function () { d3.select(svg).transition().duration(300).call(zoom.scaleBy, 1 / 1.8); });
    document.getElementById('zreset').addEventListener('click', reset);

    /* focus on a region */
    var REGION_VIEW = {
      'Europe': [10, 52, 4.2], 'North America': [-98, 40, 2.4], 'Latin America': [-65, -15, 2.4],
      'Asia': [95, 30, 2.1], 'Middle East': [48, 28, 4], 'Africa': [18, 2, 2.4], 'Oceania': [140, -28, 2.8]
    };
    function focusRegion(r) {
      var v = REGION_VIEW[r];
      if (!v) return reset();
      var p = proj([v[0], v[1]]);
      flyTo(p, v[2]);
    }

    /* ---------- filters (data driven; the list cards are optional) ---------- */
    var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
    var cardById = {}; cards.forEach(function (c) { cardById[c.dataset.id] = c; });
    var hay = {};
    labs.forEach(function (l) { hay[l.id] = [l.name, l.alias || '', l.city, l.country, l.region, l.summary, (l.focus || []).join(' '), TYPES[l.type] || ''].join(' ').toLowerCase(); });
    var q = document.getElementById('q'),
      typeBtns = document.querySelectorAll('.chips [data-type]'),
      legBtns = document.querySelectorAll('.legend [data-type]'),
      regionPills = document.querySelectorAll('.map-regions [data-region]'),
      regionSel = document.getElementById('region'),
      focusSel = document.getElementById('focus'),
      countEl = document.getElementById('count'),
      activitySel = document.getElementById('activity'),
      weightsSel = document.getElementById('weights'),
      sortSel = document.getElementById('sort'),
      clearBtn = document.getElementById('clear-filters'),
      emptyClearBtn = document.getElementById('empty-clear'),
      fcountEl = document.getElementById('fcount'),
      moreFilters = document.getElementById('more-filters'),
      recentSec = document.getElementById('recent-section');

    var state = { q: '', type: 'all', region: 'all', focus: 'all', activity: 'all', weights: 'all', sort: sortSel ? sortSel.value : 'recent' };
    var visible = {};

    function setSelectIfValid(sel, val) {
      if (!sel || !val) return false;
      for (var i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === val) { sel.value = val; return true; }
      }
      return false;
    }

    function syncUI() {
      if (q && q.value !== state.q) q.value = state.q;
      typeBtns.forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.type === state.type ? 'true' : 'false'); });
      legBtns.forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.type === state.type ? 'true' : 'false'); });
      regionPills.forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.region === state.region ? 'true' : 'false'); });
      if (regionSel) regionSel.value = state.region;
      if (focusSel) focusSel.value = state.focus;
      if (activitySel) activitySel.value = state.activity;
      if (weightsSel) weightsSel.value = state.weights;
      if (sortSel) sortSel.value = state.sort;
    }

    function syncURL() {
      if (!window.history || !window.history.replaceState) return;
      var p = new URLSearchParams();
      if (state.q.trim()) p.set('q', state.q.trim());
      if (state.type !== 'all') p.set('type', state.type);
      if (state.region !== 'all') p.set('region', state.region);
      if (state.focus !== 'all') p.set('focus', state.focus);
      if (state.activity !== 'all') p.set('activity', state.activity);
      if (state.weights !== 'all') p.set('weights', state.weights);
      if (state.sort && state.sort !== 'recent') p.set('sort', state.sort);
      var qs = p.toString();
      var next = location.pathname + (qs ? '?' + qs : '') + location.hash;
      if (next !== location.pathname + location.search + location.hash) {
        history.replaceState(null, '', next);
      }
    }

    function applySort() {
      var gridEl = document.getElementById('grid'); if (!gridEl) return;
      var order = labs.slice();
      if (state.sort === 'recent') {
        order.sort(function (a, b) {
          var x = a.fresh && a.fresh.days != null ? a.fresh.days : 99999;
          var y = b.fresh && b.fresh.days != null ? b.fresh.days : 99999;
          return x !== y ? x - y : a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
        });
      } else {
        order.sort(function (a, b) { return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }); });
      }
      order.forEach(function (l) { var c = cardById[l.id]; if (c) gridEl.appendChild(c); });
    }

    function apply(skipUrl) {
      var n = 0, term = state.q.trim().toLowerCase();
      labs.forEach(function (l) {
        var ok = (state.type === 'all' || l.type === state.type) &&
          (state.region === 'all' || l.region === state.region) &&
          (state.focus === 'all' || (l.focus || []).some(function (f) { return f.toLowerCase() === state.focus; })) &&
          (state.activity === 'all' || (l.fresh && l.fresh.status === state.activity)) &&
          (state.weights === 'all' || (l.lic && l.lic.weights && l.lic.weights.status === state.weights)) &&
          (!term || hay[l.id].indexOf(term) > -1);
        visible[l.id] = ok;
        if (ok) n++;
        var c = cardById[l.id]; if (c) c.hidden = !ok;
        var pin = pins[l.id]; if (pin) pin.node.classList.toggle('dim', !ok);
      });
      if (countEl) countEl.textContent = n + (n === 1 ? ' lab' : ' labs');
      var em = document.getElementById('empty'); if (em) em.hidden = n !== 0;
      var hasActive = !!(term || state.type !== 'all' || state.region !== 'all' || state.focus !== 'all' || state.activity !== 'all' || state.weights !== 'all');
      if (clearBtn) clearBtn.hidden = !hasActive;
      if (recentSec) recentSec.hidden = hasActive;
      if (fcountEl) {
        var extra = (state.activity !== 'all' ? 1 : 0) + (state.weights !== 'all' ? 1 : 0) + (state.sort !== 'recent' ? 1 : 0);
        fcountEl.textContent = String(extra);
        fcountEl.hidden = extra === 0;
      }
      syncUI();
      if (!skipUrl) syncURL();
    }

    function clearAll() {
      state.q = ''; state.type = 'all'; state.region = 'all'; state.focus = 'all';
      state.activity = 'all'; state.weights = 'all'; state.sort = 'recent';
      applySort();
      apply();
      reset();
    }

    function setType(t) {
      state.type = t;
      apply();
    }

    function setRegion(r) {
      state.region = r;
      apply();
      focusRegion(r === 'all' ? null : r);
    }

    if (q) q.addEventListener('input', function () { state.q = q.value; apply(); });
    typeBtns.forEach(function (b) { b.addEventListener('click', function () { setType(b.dataset.type); }); });
    legBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        setType(state.type === b.dataset.type ? 'all' : b.dataset.type);
      });
    });
    regionPills.forEach(function (b) { b.addEventListener('click', function () { setRegion(b.dataset.region); }); });
    if (regionSel) regionSel.addEventListener('change', function () { setRegion(regionSel.value); });
    if (focusSel) focusSel.addEventListener('change', function () { state.focus = focusSel.value; apply(); });
    if (activitySel) activitySel.addEventListener('change', function () { state.activity = activitySel.value; apply(); });
    if (weightsSel) weightsSel.addEventListener('change', function () { state.weights = weightsSel.value; apply(); });
    if (sortSel) sortSel.addEventListener('change', function () { state.sort = sortSel.value; applySort(); apply(); });
    if (clearBtn) clearBtn.addEventListener('click', clearAll);
    if (emptyClearBtn) emptyClearBtn.addEventListener('click', clearAll);

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (peek.classList.contains('show')) closePeek();
        if (moreFilters && moreFilters.open) moreFilters.open = false;
      }
    });
    document.addEventListener('click', function (e) {
      if (moreFilters && moreFilters.open && !moreFilters.contains(e.target)) moreFilters.open = false;
    });

    cards.forEach(function (c) {
      c.addEventListener('mouseenter', function () { var o = pins[c.dataset.id]; if (o) o.node.classList.add('on'); });
      c.addEventListener('mouseleave', function () { var o = pins[c.dataset.id]; if (o && !peek.classList.contains('show')) o.node.classList.remove('on'); });
    });
    var shuffleBtn = document.getElementById('shuffle');
    if (shuffleBtn) shuffleBtn.addEventListener('click', function () {
      var vis = labs.filter(function (l) { return visible[l.id]; });
      if (!vis.length) return;
      var l = vis[Math.floor(Math.random() * vis.length)];
      if (!full) host.scrollIntoView({ behavior: 'smooth', block: 'center' });
      select(l.id, true);
    });
    var fp = document.querySelector('.fm-panel'); if (fp && window.innerWidth < 760) fp.removeAttribute('open');

    /* hydrate from URL query params */
    var params = new URLSearchParams(location.search);
    if (params.get('q')) state.q = params.get('q');
    if (params.get('type') && TYPES[params.get('type')]) state.type = params.get('type');
    if (params.get('region') && setSelectIfValid(regionSel, params.get('region'))) state.region = params.get('region');
    if (params.get('focus') && setSelectIfValid(focusSel, params.get('focus'))) state.focus = params.get('focus');
    if (params.get('activity') && setSelectIfValid(activitySel, params.get('activity'))) state.activity = params.get('activity');
    if (params.get('weights') && setSelectIfValid(weightsSel, params.get('weights'))) state.weights = params.get('weights');
    if (params.get('sort') && setSelectIfValid(sortSel, params.get('sort'))) state.sort = params.get('sort');

    applySort();
    apply(true);
    var hash = location.hash.replace('#', '');
    if (hash && pins[hash]) setTimeout(function () { select(hash, true); }, 300);
    else if (state.region !== 'all') setTimeout(function () { focusRegion(state.region); }, 250);
  }

  /* ---------- horizontal rail scroll controls ---------- */
  (function () {
    var rail = document.getElementById('rail');
    var prev = document.getElementById('rail-prev');
    var next = document.getElementById('rail-next');
    if (!rail || !prev || !next) return;
    function update() {
      prev.disabled = rail.scrollLeft <= 4;
      next.disabled = rail.scrollLeft + rail.clientWidth >= rail.scrollWidth - 4;
    }
    prev.addEventListener('click', function () { rail.scrollBy({ left: -Math.max(280, rail.clientWidth * 0.8), behavior: 'smooth' }); });
    next.addEventListener('click', function () { rail.scrollBy({ left: Math.max(280, rail.clientWidth * 0.8), behavior: 'smooth' }); });
    rail.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    update();
  })();

  /* ---------- founder profile: interactive journey, publications, and film cinema ---------- */
  (function () {
    /* dual-track career timeline filter */
    var jlist = document.getElementById('jlist');
    var jbtns = document.querySelectorAll('[data-jtrack]');
    var jcount = document.getElementById('jcount');
    if (jlist && jbtns.length) {
      var jitems = Array.prototype.slice.call(jlist.querySelectorAll('li'));
      jbtns.forEach(function (b) {
        b.addEventListener('click', function () {
          var tr = b.dataset.jtrack, n = 0;
          jbtns.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
          jitems.forEach(function (li) {
            var ok = tr === 'all' || li.dataset.track === tr;
            li.hidden = !ok;
            if (ok) n++;
          });
          if (jcount) jcount.textContent = n + (n === 1 ? ' milestone' : ' milestones');
        });
      });
    }

    /* publications topic + text filter */
    var publist = document.getElementById('publist');
    var pbtns = document.querySelectorAll('[data-ptopic]');
    var pubq = document.getElementById('pubq');
    if (publist && pbtns.length) {
      var pitems = Array.prototype.slice.call(publist.querySelectorAll('li'));
      var ptopic = 'all';
      function applyPubs() {
        var term = (pubq ? pubq.value : '').trim().toLowerCase();
        pitems.forEach(function (li) {
          var ok = (ptopic === 'all' || li.dataset.topic === ptopic) && (!term || (li.dataset.search || '').indexOf(term) > -1);
          li.hidden = !ok;
        });
      }
      pbtns.forEach(function (b) {
        b.addEventListener('click', function () {
          ptopic = b.dataset.ptopic;
          pbtns.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
          applyPubs();
        });
      });
      if (pubq) pubq.addEventListener('input', applyPubs);
    }

    /* interactive inline YouTube film stage */
    var fstage = document.getElementById('fstage');
    var fplay = document.getElementById('fplay');
    var ftiles = document.querySelectorAll('.ftile');
    if (fstage && fplay && ftiles.length) {
      var ftitle = document.getElementById('ftitle');
      var fdur = document.getElementById('fdur');
      var fnote = document.getElementById('fnote');
      function loadEmbed(yt, title) {
        fplay.textContent = '';
        var ifr = document.createElement('iframe');
        ifr.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(yt) + '?autoplay=1&rel=0';
        ifr.title = title || 'Renaissance Labs film';
        ifr.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture';
        ifr.allowFullscreen = true;
        fplay.appendChild(ifr);
      }
      function showPoster(yt, title) {
        fplay.textContent = '';
        var im = new Image();
        im.id = 'fthumb';
        im.src = 'https://i.ytimg.com/vi/' + encodeURIComponent(yt) + '/hqdefault.jpg';
        im.alt = title || '';
        im.width = 640; im.height = 360;
        var btn = h('span', 'fplay-btn', '▶');
        btn.setAttribute('aria-hidden', 'true');
        fplay.appendChild(im);
        fplay.appendChild(btn);
        fplay.setAttribute('aria-label', 'Play ' + (title || 'film'));
      }
      fplay.addEventListener('click', function () {
        if (fplay.querySelector('iframe')) return;
        loadEmbed(fstage.dataset.yt, ftitle ? ftitle.textContent : '');
      });
      ftiles.forEach(function (t) {
        t.addEventListener('click', function () {
          ftiles.forEach(function (x) { x.setAttribute('aria-pressed', x === t ? 'true' : 'false'); });
          fstage.dataset.yt = t.dataset.yt;
          if (ftitle) ftitle.textContent = t.dataset.title || '';
          if (fdur) fdur.textContent = t.dataset.dur || '';
          if (fnote) fnote.textContent = t.dataset.note || '';
          showPoster(t.dataset.yt, t.dataset.title);
        });
      });
    }

    /* Open Impact community page (/impact/) */
    var impList = document.getElementById('imp-list');
    if (impList) {
      var impRows = Array.from(impList.querySelectorAll('.imp-row'));
      var impQ = document.getElementById('imp-q');
      var impRegion = document.getElementById('imp-region');
      var impSort = document.getElementById('imp-sort');
      var impClear = document.getElementById('imp-clear');
      var impEmptyClear = document.getElementById('imp-empty-clear');
      var impCount = document.getElementById('imp-count');
      var impEmpty = document.getElementById('imp-empty');
      var impBtns = Array.from(document.querySelectorAll('[data-imp-type]'));
      var impType = 'all';

      function applyImpact() {
        var term = (impQ ? impQ.value : '').trim().toLowerCase();
        var reg = impRegion ? impRegion.value : 'all';
        var sortBy = impSort ? impSort.value : 'dl30';

        impRows.sort(function (a, b) {
          if (sortBy === 'name') return (a.dataset.name || '').localeCompare(b.dataset.name || '');
          var av = Number(a.dataset[sortBy] || 0);
          var bv = Number(b.dataset[sortBy] || 0);
          return bv - av || (a.dataset.name || '').localeCompare(b.dataset.name || '');
        });
        var frag = document.createDocumentFragment();
        var vis = 0;
        impRows.forEach(function (r) {
          var ok = (impType === 'all' || r.dataset.type === impType) &&
            (reg === 'all' || r.dataset.region === reg) &&
            (!term || (r.dataset.search || '').indexOf(term) > -1);
          r.hidden = !ok;
          if (ok) vis++;
          frag.appendChild(r);
        });
        impList.appendChild(frag);
        if (impCount) impCount.textContent = vis + (vis === 1 ? ' lab' : ' labs');
        if (impEmpty) impEmpty.hidden = vis !== 0;
        if (impClear) impClear.hidden = !(term || reg !== 'all' || impType !== 'all');
      }

      function clearImpact() {
        if (impQ) impQ.value = '';
        if (impRegion) impRegion.value = 'all';
        impType = 'all';
        impBtns.forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.impType === 'all' ? 'true' : 'false'); });
        applyImpact();
      }

      if (impQ) impQ.addEventListener('input', applyImpact);
      if (impRegion) impRegion.addEventListener('change', applyImpact);
      if (impSort) impSort.addEventListener('change', applyImpact);
      if (impClear) impClear.addEventListener('click', clearImpact);
      if (impEmptyClear) impEmptyClear.addEventListener('click', clearImpact);
      impBtns.forEach(function (b) {
        b.addEventListener('click', function () {
          impType = b.dataset.impType;
          impBtns.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
          applyImpact();
        });
      });
    }
  })();
})();
