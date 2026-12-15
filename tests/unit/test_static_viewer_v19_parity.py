"""Unit & Node.js DOM verification for the v19 30-year offline Pet-Rock static viewer.

Verifies that exporting a full-catalog seeded edition produces a 100% offline-capable
bundle with:
  - Daylight Porcelain (#F3F1EC) / Deep Obsidian (#0A0E12) dual themes + [T] toggle
  - Quadripartite R3 Firewall (incl. Jacky Liang 2026 & P06 living-person redaction)
  - HonestDiD Breakdown Fan & Manski Bounds with strictly 0 <path>/<polyline>/<line>/<circle>/<linearGradient>
  - Dual-Modality BJS NCVS vs. FBI Gap + 1870–2024 Census Taxonomy Breaks
  - 50-State + D.C. Albers Equal-Area Map (51 states + 3 Indigenous treaty polygons)
  - Provenance Lineage DAG & HRDAG MSE Capture-Recapture Intervals
  - Zero external CDN references and passing verify_archival_edition checks
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from sonderance.ingestion.batch_manifests import list_bundled_manifests
from sonderance.ingestion.full_catalog import seed_full_catalog
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.understanding.archival_export import (
    export_archival_edition,
    verify_archival_edition,
)


def _extract_svg_fragments(html: str, chart_kind: str) -> list[str]:
    pattern = re.compile(
        rf'<svg\b[^>]*data-chart-kind="{re.escape(chart_kind)}"[^>]*>.*?</svg>',
        re.DOTALL,
    )
    return pattern.findall(html)


def test_static_viewer_v19_parity_full_catalog_offline_renderers(tmp_path: Path) -> None:
    db_path = tmp_path / "sonderance_petrock_v19.sqlite"
    cas_dir = tmp_path / "cas"
    out_dir = tmp_path / "edition-2026-12-v19"

    engine = build_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    with session_factory() as session:
        seed_report = seed_full_catalog(
            session,
            cas,
            include_curated=True,
            mint_snapshot=True,
        )
        assert seed_report.manifests_executed_count == len(list_bundled_manifests())
        assert seed_report.table_counts["analytical_runs"] >= 16
        assert seed_report.table_counts["r3_cases"] >= 20
        session.commit()

    with session_factory() as session:
        export_summary = export_archival_edition(
            session,
            cas,
            out_dir,
            edition_tag="2026.12-v19-parity",
            title="Sonderance 30-Year Offline v19 Parity Edition",
        )
        assert export_summary.exported_assertion_count >= 20
        assert export_summary.exported_run_count >= 6
        assert "index.html" in export_summary.file_digests

    verification = verify_archival_edition(out_dir)
    assert verification.is_valid is True, verification.errors
    assert verification.errors == ()
    assert verification.verified_file_count >= 8

    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (out_dir / "viewer" / "styles.css").read_text(encoding="utf-8")
    app_js = (out_dir / "viewer" / "app.js").read_text(encoding="utf-8")
    edition_data_js = (out_dir / "viewer" / "edition_data.js").read_text(encoding="utf-8")

    # 1. Verify v19 dual-theme tokens & zero external URLs in HTML/CSS
    assert "#F3F1EC" in styles_css or "#f3f1ec" in styles_css
    assert "#0A0E12" in styles_css or "#0a0e12" in styles_css
    assert 'data-theme="dark"' in styles_css
    assert "http://" not in styles_css and "https://" not in styles_css
    assert 'data-testid="offline-theme-toggle"' in index_html
    assert 'id="r3-firewall-container"' in index_html
    assert 'id="provenance-dag-container"' in index_html
    assert 'id="stratification-audit-container"' in index_html
    assert 'id="dual-modality-container"' in index_html
    assert 'id="albers-map-container"' in index_html

    # 2. Verify compiled edition_data.js payload sections
    prefix = "window.__SONDERANCE_ARCHIVAL_EDITION__ = "
    assert edition_data_js.startswith(prefix)
    payload = json.loads(edition_data_js[len(prefix) :].rstrip(";\n "))

    assert len(payload["r3_cases"]) >= 1
    assert any("liang" in c["event_label"].lower() for c in payload["r3_cases"])
    assert all(c["private_living_persons_redacted"] is True for c in payload["r3_cases"])

    strat = payload.get("corpus_stratification")
    assert isinstance(strat, dict)
    assert strat["total_cases"] >= 80
    assert payload["edition_metadata"]["counts"]["case_profiles"] == strat["total_cases"]
    assert 0.0 < strat["scale_stratum_shannon_evenness"] <= 1.0
    assert 0.0 <= strat["non_lethal_case_share"] <= 1.0
    assert isinstance(strat.get("mse_dark_figure_projection"), dict)
    assert len(strat["mse_dark_figure_projection"]["channels"]) == 3

    assert len(payload["provenance_chains"]) >= 1
    assert len(payload["dual_modality_panel"]["rows"]) >= 5
    assert len(payload["census_taxonomy_breaks"]) >= 6
    assert len(payload["state_spatial_panel"]["rows"]) == 51
    assert len(payload["albers_cartography"]["states"]) == 51
    assert len(payload["albers_cartography"]["treaties"]) == 3

    honest_runs = [
        r
        for r in payload["analytical_runs"]
        if (r.get("chart_spec") or {}).get("kind") == "honest_did"
    ]
    assert len(honest_runs) >= 1
    assert all(r["forbid_central_point_line"] is True for r in honest_runs)

    mse_runs = [
        r
        for r in payload["analytical_runs"]
        if (r.get("chart_spec") or {}).get("kind") == "mse_capture_recapture"
    ]
    assert len(mse_runs) >= 1

    # 3. Execute edition_data.js + app.js in Node.js with rich mock DOM & audit every SVG renderer
    node_bin = shutil.which("node")
    assert node_bin is not None
    assert "renderHonestDidSvg" in app_js

    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const editionDataSrc = fs.readFileSync(process.argv[1], "utf8");
const appJsSrc = fs.readFileSync(process.argv[2], "utf8");

function makeElement(id) {
  const attrs = {};
  const listeners = {};
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    hidden: false,
    className: "",
    classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k] || null; },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatch(ev, evtObj) { (listeners[ev] || []).forEach((fn) => fn(evtObj || {})); },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    focus() {},
    scrollIntoView() {},
  };
}

const elIds = [
  "edition-tag-badge", "edition-title-heading", "edition-subtitle", "summary-metrics-grid",
  "search-input", "kind-filter", "risk-filter", "search-status-line", "knowledge-results",
  "witness-list", "witness-detail-pane", "r3-firewall-container", "provenance-dag-container",
  "stratification-audit-container", "forecasts-container", "runs-container",
  "dual-modality-container", "albers-map-container",
  "manifest-digests-table-wrap", "merkle-snapshots-list", "drop-zone", "integrity-file-input",
  "verification-results", "theme-toggle-btn", "theme-toggle-label",
  "panel-knowledge", "panel-witnesses", "panel-quantitative", "panel-integrity",
  "tab-btn-knowledge", "tab-btn-witnesses", "tab-btn-quantitative", "tab-btn-integrity",
];
const elements = {};
for (const id of elIds) elements[id] = makeElement(id);
const docAttrs = { "data-theme": "light" };
const storage = {};
const winListeners = {};
const ctx = {
  window: {
    location: { protocol: "file:" },
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
    },
    addEventListener(ev, fn) { (winListeners[ev] = winListeners[ev] || []).push(fn); },
    crypto: { subtle: null },
  },
  document: {
    documentElement: {
      getAttribute: (k) => docAttrs[k] || null,
      setAttribute: (k, v) => { docAttrs[k] = String(v); },
    },
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener(ev, fn) {
      if (ev === "DOMContentLoaded") fn();
    },
  },
  console,
  URL,
  Blob,
  TextEncoder,
};
ctx.globalThis = ctx;
ctx.window.document = ctx.document;
vm.createContext(ctx);
vm.runInContext(editionDataSrc, ctx);
vm.runInContext(appJsSrc, ctx);

// Trigger theme toggle click & verify light -> dark -> light
const initialTheme = docAttrs["data-theme"];
elements["theme-toggle-btn"].dispatch("click");
const toggledTheme = docAttrs["data-theme"];

process.stdout.write(JSON.stringify({
  initialTheme,
  toggledTheme,
  r3Html: elements["r3-firewall-container"].innerHTML,
  provHtml: elements["provenance-dag-container"].innerHTML,
  stratHtml: elements["stratification-audit-container"].innerHTML,
  dualHtml: elements["dual-modality-container"].innerHTML,
  albersHtml: elements["albers-map-container"].innerHTML,
  runsHtml: elements["runs-container"].innerHTML,
  forecastsHtml: elements["forecasts-container"].innerHTML,
}));
"""
    proc = subprocess.run(
        [
            node_bin,
            "-e",
            node_script,
            str(out_dir / "viewer" / "edition_data.js"),
            str(out_dir / "viewer" / "app.js"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    dom = json.loads(proc.stdout)

    assert dom["initialTheme"] == "light"
    assert dom["toggledTheme"] == "dark"

    # (1) Quadripartite R3 Firewall
    r3_svgs = _extract_svg_fragments(dom["r3Html"], "r3-quadripartite-firewall")
    assert len(r3_svgs) >= 1
    assert "P06" in dom["r3Html"]
    assert "Liang" in dom["r3Html"]

    # (2) Provenance Lineage DAG
    prov_svgs = _extract_svg_fragments(dom["provHtml"], "provenance-lineage-dag")
    assert len(prov_svgs) == 1

    # (2b) Corpus Stratification & Selection-Bias Audit
    strat_svgs = _extract_svg_fragments(dom["stratHtml"], "corpus-stratification")
    assert len(strat_svgs) == 1
    assert "Shannon" in dom["stratHtml"]
    assert "HRDAG MSE" in dom["stratHtml"]

    # (3) Dual-Modality Gap + 1870–2024 Census Taxonomy Breaks
    assert len(_extract_svg_fragments(dom["dualHtml"], "dual-modality-gap")) == 1
    assert len(_extract_svg_fragments(dom["dualHtml"], "census-taxonomy-breaks")) == 1
    assert "2021" in dom["dualHtml"]

    # (4) 50-State + D.C. Albers Equal-Area Map + 3 Indigenous Treaty Polygons
    albers_svgs = _extract_svg_fragments(dom["albersHtml"], "albers-spatial-map")
    assert len(albers_svgs) == 1
    assert len(re.findall(r'data-state-abbr="[A-Z]{2}"', albers_svgs[0])) == 51
    assert len(re.findall(r'data-treaty-id="', albers_svgs[0])) == 3

    # (5) HonestDiD & Manski Bounds: STRICT Ring-0 zero central-line / forbidden-element check
    honest_svgs = _extract_svg_fragments(dom["runsHtml"], "honest-did")
    assert len(honest_svgs) >= 1
    for svg in honest_svgs:
        assert 'data-forbid-central-line="true"' in svg
        for forbidden_tag in ("<path", "<polyline", "<line", "<circle", "<linearGradient"):
            assert forbidden_tag not in svg, f"Forbidden {forbidden_tag} found in HonestDiD SVG"

    manski_svgs = _extract_svg_fragments(
        dom["forecastsHtml"] + dom["runsHtml"], "manski-bounds"
    )
    assert len(manski_svgs) >= 1
    for svg in manski_svgs:
        assert 'data-forbid-central-line="true"' in svg
        for forbidden_tag in ("<path", "<polyline", "<line", "<circle", "<linearGradient"):
            assert forbidden_tag not in svg, f"Forbidden {forbidden_tag} found in Manski SVG"

    # (6) HRDAG MSE Capture-Recapture Intervals
    mse_svgs = _extract_svg_fragments(dom["runsHtml"], "mse-capture-recapture")
    assert len(mse_svgs) >= 1
