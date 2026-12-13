// Static build for GitHub Pages: there is no Python server here, so every
// answer is read from results precomputed with the same code (see
// scripts/build_pages.py). Loaded before app.js, which picks up this api().
window.QPRINT_STATIC = true;

const _cache = {};
async function _load(name) {
  if (!_cache[name]) {
    const res = await fetch(`data/${name}.json`);
    if (!res.ok) throw new Error(`Could not load ${name}.json`);
    _cache[name] = await res.json();
  }
  return _cache[name];
}

async function staticApi(path, body) {
  switch (path) {
    case "/api/status": return _load("status");
    case "/api/fingerprints": return _load("fingerprints");
    case "/api/real": return _load("real");
    case "/api/drift": return (await _load("drift"))[body.device];
    case "/api/verify": {
      const table = await _load(`verify_${body.claimed}`);
      const level = body.actual === "simulator" ? 1 : body.drift;
      const runs = table[`${body.actual}|${level.toFixed(1)}`];
      if (!runs) throw new Error("No precomputed result for that setting.");
      await new Promise((r) => setTimeout(r, 350));   // a short pause, like a real probe run
      return runs[Math.floor(Math.random() * runs.length)];
    }
    case "/api/enrol":
      throw new Error("Enrolment runs in the full version. Clone the repository or open the Colab notebook to enrol again.");
  }
  throw new Error(`Unknown request: ${path}`);
}
