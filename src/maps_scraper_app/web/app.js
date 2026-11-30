/* Live map + scanning UI. Internet-only. */
(function () {
  var map = L.map('map').setView([24.7136, 46.6753], 11); // Riyadh default
  // ONLY OpenStreetMap tiles (internet); no offline packages.
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; OpenStreetMap contributors'
  }).addTo(map);

  var markers = L.layerGroup().addTo(map);
  var foundIds = {};
  var scanned = 0, unique = 0, matching = 0, requests = 0;

  function $(id) { return document.getElementById(id); }
  function setStatus(msg) { $('status').textContent = msg; }
  function setBar(pct) { $('barFill').style.width = Math.max(0, Math.min(100, pct)) + '%'; }

  // internet check
  fetch('/api/online').then(function (r) { return r.json(); }).then(function (d) {
    var b = $('online');
    b.textContent = d.online ? 'online ✓' : 'offline ✗';
    b.className = 'badge ' + (d.online ? 'ok' : 'bad');
  }).catch(function () { $('online').textContent = 'unknown'; });

  $('locateBtn').addEventListener('click', function () {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(function (pos) {
      map.setView([pos.coords.latitude, pos.coords.longitude], 14);
    });
  });

  function providersSelected() {
    return Array.prototype.slice.call(document.querySelectorAll('input[name="prov"]:checked'))
      .map(function (el) { return el.value; });
  }

  function addMarker(p) {
    if (p.lat == null || p.lon == null) return;
    var html = '<b>' + esc(p.name || '(no name)') + '</b><br/>' +
      esc(p.address || '') + '<br/>' +
      (p.phone ? '📞 ' + esc(p.phone) + '<br/>' : '') +
      (p.website ? '🌐 <a href="' + esc(p.website) + '" target="_blank">website</a><br/>' : '') +
      (p.rating != null ? '⭐ ' + p.rating + ' (' + (p.reviews_count || 0) + ')<br/>' : '') +
      '<small>' + esc(p.provider) + '</small>';
    L.marker([p.lat, p.lon]).addTo(markers).bindPopup(html);
  }

  function addRow(p) {
    var div = document.createElement('div');
    div.className = 'rowitem' + (p.duplicate_of ? ' dup' : '') + (p.complete === false ? ' incomplete' : '');
    div.innerHTML =
      '<b>' + esc(p.name || '(no name)') + '</b> ' +
      '<span class="prov">' + esc(p.provider) + '</span>' +
      (p.duplicate_of ? ' <span class="tag">duplicate</span>' : '') +
      (p.complete === false ? ' <span class="tag warn">incomplete: ' + esc((p.missing_fields || []).join(', ')) + '</span>' : '') +
      '<br/><small>' + esc(p.address || '') + ' · ' + (p.lat != null ? p.lat.toFixed(5) + ',' + p.lon.toFixed(5) : 'no coords') + '</small>';
    $('list').prepend(div);
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function onEvent(ev) {
    switch (ev.type) {
      case 'start': setStatus('بدء المسح… / starting'); setBar(5); break;
      case 'online': setStatus('متصل… / online'); break;
      case 'tiles':
        setStatus('تقسيم المنطقة: ' + ev.count + ' خلية / tiles'); break;
      case 'found':
        scanned++; $('scanned').textContent = scanned;
        if (!foundIds[ev.place.id]) { foundIds[ev.place.id] = 1; unique++; $('unique').textContent = unique; }
        addMarker(ev.place); addRow(ev.place); break;
      case 'progress':
        if (ev.of) setBar(10 + 80 * (ev.tile / ev.of)); break;
      case 'merge': setBar(90); break;
      case 'error': console.warn('provider error', ev); break;
      case 'fatal': setStatus('خطأ: ' + ev.message); setBar(0); break;
      case 'done':
        matching = ev.matching || 0; $('matching').textContent = matching;
        $('unique').textContent = ev.unique || unique; $('scanned').textContent = ev.scanned || scanned;
        if (ev.verification && ev.verification.requests_made) { requests = ev.verification.requests_made; $('requests').textContent = requests; }
        setBar(100);
        setStatus((ev.verification && ev.verification.complete) ? 'اكتمل ✓ / complete' : 'انتهى مع ملاحظات / done (see verification)');
        $('verification').textContent = JSON.stringify(ev.verification || {}, null, 2);
        renderDownloads(ev.scan_id, ev.artifacts || {});
        break;
    }
  }

  function renderDownloads(scanId, artifacts) {
    var names = ['results.jsonl', 'results.csv', 'verification.json', 'run.json'];
    $('downloads').innerHTML = names.map(function (n) {
      return '<a class="dl" href="/api/scan/' + scanId + '/' + n + '" download>⬇ ' + n + '</a>';
    }).join(' ');
  }

  $('scanForm').addEventListener('submit', function (e) {
    e.preventDefault();
    scanned = 0; unique = 0; matching = 0; requests = 0; foundIds = {};
    $('scanned').textContent = '0'; $('unique').textContent = '0'; $('matching').textContent = '0'; $('requests').textContent = '0';
    $('list').innerHTML = ''; $('verification').textContent = ''; $('downloads').innerHTML = '';
    markers.clearLayers(); setBar(0);

    var provs = providersSelected();
    if (!provs.length) { setStatus('اختر مصدراً واحداً على الأقل / pick a provider'); return; }

    var payload = {
      query: $('query').value.trim(),
      providers: provs,
      cell_size_m: Number($('cellSize').value) || 1500,
      required_fields: $('require').value.trim() || undefined,
      categories: $('categories').value.trim() || undefined,
      min_rating: $('minRating').value ? Number($('minRating').value) : undefined,
      max_results: $('maxResults').value ? Number($('maxResults').value) : undefined
    };
    if ($('useBounds').checked) {
      var b = map.getBounds();
      payload.bbox = { min_lon: b.getWest(), min_lat: b.getSouth(), max_lon: b.getEast(), max_lat: b.getNorth() };
    }

    $('scanBtn').disabled = true;
    fetch('/api/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.scan_id) throw new Error('no scan id');
        var es = new EventSource(d.events);
        es.onmessage = function (m) { try { onEvent(JSON.parse(m.data)); } catch (err) {} };
        es.addEventListener('done', function () { es.close(); $('scanBtn').disabled = false; });
        es.onerror = function () { es.close(); $('scanBtn').disabled = false; };
      })
      .catch(function (err) { setStatus('خطأ: ' + err.message); $('scanBtn').disabled = false; });
  });
})();
