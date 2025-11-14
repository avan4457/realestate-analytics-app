// helper DOM
const fetchBtn = document.getElementById('fetchBtn');
const suburbInput = document.getElementById('suburb');
const statusEl = document.getElementById('status');
const summaryCards = document.getElementById('summaryCards');
const insightBox = document.getElementById('insightBox');
const tableWrap = document.getElementById('tableWrap');

let markersLayer = null;

function setStatus(t) {
  statusEl.innerText = `Status: ${t}`;
}

async function fetchAnalysis() {
  setStatus('fetching...');
  summaryCards.innerHTML = '';
  insightBox.innerText = '';
  tableWrap.innerHTML = '';

  // tolerate missing suburb input in the DOM (fallback to known suburb)
  const suburb = (suburbInput && suburbInput.value && suburbInput.value.trim()) || 'Belmont North';
  try {
    let url;

    url = `/api/properties?suburb=${encodeURIComponent(suburb)}`;
    const res = await fetch(url, { headers: { 'Authorization': 'Bearer test' } });
    const data = await res.json();
    if (data.analysis) {
      render(data.analysis, data.results);
      setStatus('done');
    } else {
      setStatus('no analysis in response');
    }
  } catch (err) {
    setStatus('error: ' + (err && err.message ? err.message : String(err)));
  }
}

function render(analysis, results) {
  // summary cards
  summaryCards.innerHTML = `
    <div class="card"><strong>Listings</strong><div>${analysis.count ?? 0}</div></div>
    <div class="card"><strong>Avg Price</strong><div>$${(analysis.overall_avg || 0).toLocaleString()}</div></div>
    <div class="card"><strong>Median</strong><div>$${(analysis.overall_median || 0).toLocaleString()}</div></div>
    <div class="card"><strong>Min / Max</strong><div>$${(analysis.min_price || 0).toLocaleString()} / $${(analysis.max_price || 0).toLocaleString()}</div></div>
  `;

  // insight
  insightBox.innerText = analysis.insight || 'No insight';

  // table of top properties (if raw results passed)
  const raw = results || [];
  const rows = (raw.slice(0, 10)).map(r => {
    const price = r.price ? `$${Number(r.price).toLocaleString()}` : '-';
    const addr = r.area_name || (r.address && `${r.address.street}, ${r.address.sal}`) || 'N/A';
    return `<tr><td>${addr}</td><td>${r.property_type || ''}</td><td>${price}</td></tr>`;
  }).join('');
  tableWrap.innerHTML = `<table><thead><tr><th>Address</th><th>Type</th><th>Price</th></tr></thead><tbody>${rows}</tbody></table>`;

}

// helper: wait for Leaflet (L) to appear, up to timeoutMs, then call cb()
function waitForLeaflet(cb, intervalMs = 200, timeoutMs = 5000) {
  const start = Date.now();
  (function check() {
    if (typeof L !== 'undefined') {
      return cb();
    }
    if (Date.now() - start >= timeoutMs) {
      console.warn('Leaflet did not load within timeout');
      return; // give up
    }
    setTimeout(check, intervalMs);
  })();
}

// attach events
// ensure we pass the function (no extra args)
fetchBtn.addEventListener('click', fetchAnalysis);

// auto-run initial
fetchAnalysis();
