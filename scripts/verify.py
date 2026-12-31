#!/usr/bin/env python3
"""Canonical local verification for E8 Platonics Studio."""
from __future__ import annotations

import ast
import html
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUMMARY_DIR = ROOT / "dist" / "verify"
WEB_DIST = ROOT / "dist" / "web"
VIEWS = ["bloom", "platonic", "e8coxeter", "quasicrystal", "polytope", "raymarched", "rootlab", "tiling", "dynkin"]
FX_MODES = ["none", "glow", "pulse", "trail", "chromatic", "kaleidoscope", "ripple",
            "spiral", "fog", "heat", "edge-glow", "aura", "voronoi", "caustic",
            "iridescent", "flowfield", "plasma", "kaleido6", "dof", "nebula",
            "wireframe", "hologram", "xray", "crystal"]
SHAPES = ["tetrahedron", "cube", "octahedron", "dodecahedron", "icosahedron"]


def run(cmd: list[str], *, cwd: Path = ROOT) -> None:
    print("$ " + " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def fail(message: str) -> None:
    raise AssertionError(message)


def check_build() -> None:
    run([sys.executable, "scripts/build_offline.py"])


def check_web_build() -> None:
    vite_cli = ROOT / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite_cli.exists():
        fail("Vite is not installed; run npm ci")
    run(["node", str(vite_cli), "build"])
    index = WEB_DIST / "index.html"
    if not index.exists():
        fail("Vite web build did not produce dist/web/index.html")
    built_html = index.read_text(encoding="utf-8")
    if 'type="importmap"' in built_html or "cdn.jsdelivr.net" in built_html:
        fail("Vite web build retained the legacy CDN import map or allowance")
    assets = WEB_DIST / "assets"
    if not any(assets.glob("*.js")) or not any(assets.glob("*.css")):
        fail("Vite web build is missing bundled JS or CSS assets")
    for name in ["e8", "e8_math", "platonic", "polytopes4d", "dynkin", "mckay", "mckay_subsets"]:
        if not (WEB_DIST / "data" / f"{name}.json").exists():
            fail(f"Vite web build is missing canonical data/{name}.json")


def check_dependency_alignment() -> None:
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    versions = {
        "three": package.get("dependencies", {}).get("three"),
        "chroma-js": package.get("dependencies", {}).get("chroma-js"),
        "simplex-noise": package.get("dependencies", {}).get("simplex-noise"),
    }
    expected_urls = {
        "three.module.js": f"https://cdn.jsdelivr.net/npm/three@{versions['three']}/build/three.module.js",
        "three.core.js": f"https://cdn.jsdelivr.net/npm/three@{versions['three']}/build/three.core.js",
        "chroma-js.js": f"https://cdn.jsdelivr.net/npm/chroma-js@{versions['chroma-js']}/+esm",
        "simplex-noise.js": f"https://cdn.jsdelivr.net/npm/simplex-noise@{versions['simplex-noise']}/+esm",
    }
    for name, version in versions.items():
        locked = lock.get("packages", {}).get(f"node_modules/{name}", {}).get("version")
        if locked != version:
            fail(f"package-lock.json has {name} {locked!r}; package.json pins {version!r}")
    direct_urls = {key: value for key, value in expected_urls.items() if key != "three.core.js"}
    for path in [ROOT / "index.html", ROOT / "scripts" / "build.py"]:
        text = path.read_text(encoding="utf-8")
        for url in direct_urls.values():
            if url not in text:
                fail(f"{path.relative_to(ROOT)} does not pin {url}")


def check_standalone_build() -> None:
    run([sys.executable, "scripts/build_singlefile.py"])
    standalone = ROOT / "dist" / "e8-studio.html"
    if not standalone.exists() or standalone.stat().st_size < 1_000_000:
        fail("Desktop standalone build is missing or unexpectedly small")
    text = standalone.read_text(encoding="utf-8")
    if "window.INLINE_DATA = " not in text or "WebGLRenderer" not in text:
        fail("Desktop standalone does not embed geometry data and Three.js")
    if any(marker in text for marker in ('src="src/', 'href="src/', 'cdn.jsdelivr.net',
                                        'manifest.webmanifest', 'serviceWorker')):
        fail("Desktop standalone has a runtime asset or PWA dependency")


def check_js_syntax() -> None:
    for path in sorted((ROOT / "src").rglob("*.js")):
        run(["node", "--check", str(path)])


def check_lifecycle_contracts() -> None:
    run(["node", "scripts/test_state_modules.mjs"])
    run(["node", "scripts/test_rank2_roots.mjs"])
    run(["node", "scripts/test_coxeter_tilings.mjs"])
    run(["node", "scripts/test_e8_quasicrystal.mjs"])
    run(["node", "scripts/test_quasicrystal_comparison.mjs"])
    run(["node", "scripts/test_coxeter_projection_alignment.mjs"])
    run(["node", "scripts/test_fx_trail.mjs"])
    run(["node", "scripts/test_resource_scope.mjs"])
    run(["node", "scripts/test_deferred_view.mjs"])
    run(["node", "scripts/test_frame_health.mjs"])
    run(["node", "scripts/test_recording_recovery.mjs"])
    run(["node", "scripts/test_export_delivery.mjs"])
    run(["node", "scripts/test_image_export_recovery.mjs"])
    run(["node", "scripts/test_geometry_exports.mjs"])
    run(["node", "scripts/test_model_files.mjs"])
    run([sys.executable, "scripts/test_print_packages.py"])
    run(["node", "scripts/test_mobile_state.mjs"])
    run(["node", "scripts/test_quantum_orbitals.mjs"])
    run(["node", "scripts/test_curriculum.mjs"])
    run(["node", "scripts/test_progress.mjs"])
    run(["node", "scripts/test_content_integrity.mjs"])
    run(["node", "scripts/test_model_contracts.mjs"])


def check_python_syntax() -> None:
    for path in sorted((ROOT / "scripts").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec", ast.PyCF_ONLY_AST)


def check_packaging_assets() -> None:
    # Uses a temporary site and local Chromium; it does not rewrite shared dist.
    run([sys.executable, "-B", "scripts/test_packaging_assets.py"])
    run([sys.executable, "-B", "scripts/test_android_apk.py", "--self-test"])
    run(["node", "scripts/test_electron_package.mjs", "--self-test"])
    run([sys.executable, "-B", "scripts/test_desktop_candidate.py"])


def load_json(name: str):
    return json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))


def check_data_invariants() -> None:
    run(["node", "scripts/generate_curriculum.mjs"])
    run(["node", "scripts/generate_stellations.mjs"])
    e8 = load_json("e8")
    if e8.get("count") != 240:
        fail("e8.count must be 240")
    roots = e8.get("roots8d", [])
    proj = e8.get("proj2d", [])
    if len(roots) != 240 or len(proj) != 240:
        fail("E8 roots8d and proj2d must each contain 240 entries")
    ring_counts = e8.get("ring_counts", [])
    ring_radii = e8.get("ring_radii", [])
    if ring_counts != [30] * 8 or len(ring_radii) != 8:
        fail("Canonical E8 Coxeter projection must have 8 rings of 30 roots")
    projected_points = {
        (round(float(p["x"]), 9), round(float(p["y"]), 9)) for p in proj
    }
    if len(projected_points) != 240:
        fail("Canonical E8 Coxeter projection must contain 240 distinct points")
    if any(len(r) != 8 for r in roots):
        fail("Every E8 root must be 8D")
    base_norm = sum(x * x for x in roots[0])
    for i, root in enumerate(roots):
        norm = sum(x * x for x in root)
        if abs(norm - base_norm) > 1e-9:
            fail(f"E8 root {i} has inconsistent norm")

    e8_math = load_json("e8_math")
    if e8_math.get("rank") != 8 or e8_math.get("dim") != 248:
        fail("e8_math rank/dim mismatch")
    if len(e8_math.get("petrie_cycle_30", [])) != 30:
        fail("petrie_cycle_30 must contain 30 root indices")
    if len(e8_math.get("simple_root_indices", [])) != 8:
        fail("simple_root_indices must contain 8 entries")
    cycle = e8_math["petrie_cycle_30"]
    if len(set(cycle)) != 30:
        fail("petrie_cycle_30 must contain 30 distinct roots")
    if {proj[i]["ring"] for i in cycle} != {7}:
        fail("petrie_cycle_30 must follow the outer canonical Coxeter orbit")
    for i, root_idx in enumerate(cycle):
        next_idx = cycle[(i + 1) % len(cycle)]
        distance_sq = sum((roots[root_idx][k] - roots[next_idx][k]) ** 2 for k in range(8))
        if abs(distance_sq - 2.0) > 1e-9:
            fail("petrie_cycle_30 must follow edges of the E8 root polytope")
    for simple, root_idx in zip(e8["simple_roots"], e8_math["simple_root_indices"]):
        if any(abs(a - b) > 1e-9 for a, b in zip(simple, roots[root_idx])):
            fail("simple_root_indices must resolve to the generated E8 simple roots")

    platonic = load_json("platonic")
    expected_platonic = {
        "tetrahedron": (4, 6),
        "cube": (8, 12),
        "octahedron": (6, 12),
        "dodecahedron": (20, 30),
        "icosahedron": (12, 30),
    }
    for name, (verts, edges) in expected_platonic.items():
        item = platonic.get(name)
        if not item or len(item.get("verts", [])) != verts or len(item.get("edges", [])) != edges:
            fail(f"Platonic data mismatch for {name}")
        if len(item.get("faces", [])) == 0:
            fail(f"Platonic data for {name} must include faces")

    polytopes = load_json("polytopes4d")
    expected_poly = {
        "5cell": (5, 10),
        "tesseract": (16, 32),
        "16cell": (8, 24),
        "24cell": (24, 96),   # 96 is correct (was 72 — codified a precompute bug)
        "600cell": (120, 720),
        "120cell": (600, 1200),  # dual of the 600-cell
    }
    for name, (verts, edges) in expected_poly.items():
        item = polytopes.get(name)
        if not item or len(item.get("verts", [])) != verts or len(item.get("edges", [])) != edges:
            fail(f"4D polytope data mismatch for {name}")

    stellations = load_json("stellations")
    expected_stellations = {
        "stellated_dodecahedron": (12, 30, 36),
        "great_dodecahedron": (12, 30, 36),
        "great_icosahedron": (12, 30, 20),
        "great_stellated_dodecahedron": (20, 30, 36),
    }
    for name, (verts, edges, faces) in expected_stellations.items():
        item = stellations.get(name)
        if not item or (len(item.get("verts", [])), len(item.get("edges", [])), len(item.get("faces", []))) != (verts, edges, faces):
            fail(f"Star-polyhedron data mismatch for {name}")

    dynkin = load_json("dynkin")
    if "E8" not in dynkin or len(dynkin["E8"].get("nodes", [])) != 8:
        fail("Dynkin data must include E8 with 8 nodes")

    mckay = load_json("mckay")
    subsets = load_json("mckay_subsets")
    for shape in SHAPES:
        if shape not in mckay:
            fail(f"mckay missing {shape}")
        if shape not in subsets or not isinstance(subsets[shape], list):
            fail(f"mckay_subsets missing list for {shape}")


def check_palette_registry() -> None:
    run(["node", "scripts/test_visual_system.mjs"])
    text = (ROOT / "src" / "ui" / "palettes.js").read_text(encoding="utf-8")
    preset_block = re.search(r"export const PALETTE_PRESETS = \{(.*?)\n\};", text, re.S)
    shift_block = re.search(r"export const SHIFT_PRESETS = \{(.*?)\n\};", text, re.S)
    if not preset_block or not shift_block:
        fail("Could not locate palette registries")
    palettes = set(re.findall(r"^\s*([A-Za-z0-9_]+):\s*\{", preset_block.group(1), re.M))
    shift_refs = re.findall(r"'([^']+)'", shift_block.group(1))
    missing = sorted({name for name in shift_refs if name not in palettes})
    if missing:
        fail("SHIFT_PRESETS references missing palettes: " + ", ".join(missing))


def find_chromium_executable() -> str | None:
    env = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if env and Path(env).exists():
        return env
    local = Path.home() / "AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe"
    if local.exists():
        return str(local)
    return None


def chromium_webgl_args() -> list[str]:
    """Use Chromium's deterministic software WebGL backend in headless tests."""
    return [
        "--no-sandbox",
        "--use-gl=angle",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
    ]


def start_server() -> tuple[ThreadingHTTPServer, str]:
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{port}"


def should_ignore_console(msg: str) -> bool:
    return "GPU stall due to ReadPixels" in msg


def assert_clean_browser_errors(page_errors: list[str], console_errors: list[str], label: str) -> None:
    if page_errors or console_errors:
        fail(f"{label} page errors={page_errors[:5]} console={console_errors[:5]}")


def check_browser_failure_helper() -> None:
    try:
        assert_clean_browser_errors(["injected page error"], [], "self-test")
    except AssertionError:
        return
    fail("Browser error helper did not fail on injected page error")


def assert_canvas_nonblank(page) -> None:
    sample = page.evaluate(
        """() => {
          const canvas = document.querySelector('canvas');
          if (!canvas || canvas.width < 2 || canvas.height < 2) return { ok:false, reason:'missing-canvas' };
          const copy = document.createElement('canvas');
          copy.width = Math.min(160, canvas.width);
          copy.height = Math.min(100, canvas.height);
          const ctx = copy.getContext('2d', { willReadFrequently: true });
          ctx.drawImage(canvas, 0, 0, copy.width, copy.height);
          const data = ctx.getImageData(0, 0, copy.width, copy.height).data;
          let lit = 0;
          for (let i = 0; i < data.length; i += 4) {
            if (data[i] + data[i+1] + data[i+2] > 24 && data[i+3] > 0) lit++;
          }
          const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
          const debugInfo = gl?.getExtension('WEBGL_debug_renderer_info');
          return {
            ok: lit > 25,
            lit,
            width: canvas.width,
            height: canvas.height,
            renderer: debugInfo ? gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL) : null,
            startup: window.__app?.startupMetrics || null,
            runtimeErrors: window.__app?.runtimeErrors?.slice(-3) || [],
          };
        }"""
    )
    if not sample.get("ok"):
        fail(f"Canvas appears blank: {sample}")


def open_checked_page(browser, url: str, *, label: str, viewport: dict[str, int] | None = None):
    resolved_viewport = viewport or {"width": 1400, "height": 900}
    page = browser.new_page(
        viewport=resolved_viewport,
        has_touch=resolved_viewport["width"] <= 760,
    )
    # CI renders through a software WebGL backend. Exercise the complete SDF
    # geometry with its low-cost shader tier so the smoke suite validates output
    # instead of benchmarking SwiftShader for several minutes.
    page.add_init_script("window.__forceSdfSafeMode = true")
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    def on_console(message):
        text = message.text
        if message.type == "error" and not should_ignore_console(text):
            console_errors.append(text)
        if "shader" in text.lower() and "error" in text.lower():
            console_errors.append(text)

    page.on("console", on_console)
    page.goto(url, timeout=30000, wait_until="commit")
    try:
        page.wait_for_function(
            """() => !!(
              window.__app
              && window.__app.params
              && window.__app.currentView
              && window.__app.startupMetrics?.firstFrameMs !== null
            )""",
            timeout=30000,
        )
    except Exception as exc:
        fail(f"{label} did not become ready: {exc}; page errors={page_errors[:5]} console={console_errors[:5]}")
    if page.locator("#welcome-card").count():
        fail(f"{label} still contains the blocking first-run welcome card")
    page.wait_for_timeout(250)
    assert_clean_browser_errors(page_errors, console_errors, label)
    assert_canvas_nonblank(page)
    return page, page_errors, console_errors


def assert_layout_accessibility(page, label: str, minimum_target: int = 24) -> None:
    metrics = page.evaluate(
        """() => {
          const visible = element => {
            const rect = element.getBoundingClientRect();
            const style = getComputedStyle(element);
            return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
          };
          const canvas = document.getElementById('canvas')?.getBoundingClientRect();
          const panel = document.getElementById('panel')?.getBoundingClientRect();
          const controls = [...document.querySelectorAll('.tab, .panel-tab, .shape-pill')]
            .filter(visible).map(element => {
              const rect = element.getBoundingClientRect();
              return { width: rect.width, height: rect.height };
            });
          const focusTarget = [...document.querySelectorAll('button, input, select, a')].find(visible);
          focusTarget?.focus();
          const focusStyle = focusTarget ? getComputedStyle(focusTarget) : null;
          return {
            viewport: { width: innerWidth, height: innerHeight },
            bodyWidth: document.body.scrollWidth,
            canvas: canvas && { width: canvas.width, height: canvas.height, left: canvas.left, right: canvas.right },
            panel: panel && { width: panel.width, left: panel.left, right: panel.right },
            controls,
            focus: focusStyle && { width: parseFloat(focusStyle.outlineWidth), style: focusStyle.outlineStyle },
          };
        }"""
    )
    if not metrics["canvas"] or metrics["canvas"]["width"] < 200 or metrics["canvas"]["height"] < 200:
        fail(f"{label} canvas layout is unusable: {metrics}")
    if metrics["bodyWidth"] > metrics["viewport"]["width"] + 2:
        fail(f"{label} has horizontal document overflow: {metrics}")
    if not metrics["focus"] or metrics["focus"]["style"] == "none" or metrics["focus"]["width"] < 2:
        fail(f"{label} visible control lacks a focus ring: {metrics}")
    too_small = [item for item in metrics["controls"] if item["height"] < minimum_target]
    if too_small:
        fail(f"{label} has undersized primary controls (<{minimum_target}px): {too_small[:5]}")


def capture_visual_evidence(page, name: str) -> None:
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SUMMARY_DIR / f"{name}.png"), full_page=False)


def exercise_build_parity(page, page_errors: list[str], console_errors: list[str], label: str) -> None:
    """Catch dependency and serializer integration regressions in every output."""
    drift = page.evaluate(
        """async () => {
          const app = window.__app;
          const set = (key, value) => app.setParam(key, value, { save: false });
          const overrides = {
            cameraPath: 'manual', cameraOrbit: false, autoZoom: false, autoModel: false,
            autoRotate: false, e8AutoRotate: false, polyAutoRotate: false,
            e8ProjectionAuto: false, autoSliders: [], bloomAuto: false,
            autoFx: false, shiftMode: 'static', intro: false, paused: false, showAmbient: false,
          };
          const saved = Object.fromEntries(Object.keys(overrides).map(key => [key, app.params[key]]));
          const savedDistance = app.params.cameraDistance;
          const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
          const sample = async () => {
            const points = [];
            const started = performance.now();
            do {
              await frame();
              points.push(app.camera.position.toArray());
            } while (performance.now() - started < 300 || points.length < 4);
            const distance = (a, b) => Math.hypot(...a.map((value, i) => value - b[i]));
            return {
              first: points[0], last: points.at(-1), frames: points.length,
              finite: points.every(point => point.every(Number.isFinite)),
              span: Math.max(...points.map(point => distance(point, points[0]))),
            };
          };
          try {
            for (const [key, value] of Object.entries(overrides)) set(key, value);
            // Reapply the current distance to synchronize pointer targets and
            // clear inertia before attributing any camera motion to noise.
            set('cameraDistance', savedDistance);
            await frame(); await frame();
            const disabled = await sample();
            set('showAmbient', true);
            await frame(); await frame();
            const enabled = await sample();
            set('showAmbient', false);
            await frame(); await frame();
            const stopped = await sample();
            return { disabled, enabled, stopped };
          } finally {
            set('cameraDistance', savedDistance);
            for (const [key, value] of Object.entries(saved)) set(key, value);
          }
        }"""
    )
    if any(not sample["finite"] or sample["frames"] < 4 for sample in drift.values()):
        fail(f"{label} camera drift produced invalid frame samples: {drift}")
    if drift["disabled"]["span"] > 1e-10 or drift["stopped"]["span"] > 1e-10:
        fail(f"{label} camera kept moving with ambient drift disabled: {drift}")
    if not 1e-7 < drift["enabled"]["span"] < 0.15:
        fail(f"{label} ambient noise did not produce a small changing camera offset: {drift}")
    if math.dist(drift["disabled"]["last"], drift["stopped"]["last"]) > 1e-10:
        fail(f"{label} disabling ambient drift did not restore the base camera pose: {drift}")

    exports = page.evaluate(
        r"""async () => {
          const app = window.__app;
          const keys = ['view', 'shape', 'shapeTwist', 'shapeSpike', 'shapeJitter',
            'poly4d', 'polyProjectionVersion', 'dynkin', 'rootSystem', 'tilingSystem',
            'tilingDensity', 'showPetrie', 'fxMode', 'fxByView'];
          const saved = Object.fromEntries(keys.map(key => [key, structuredClone(app.params[key])]));
          const set = (key, value) => app.setParam(key, value, { save: false });
          const select = async (view, settings = {}) => {
            set('view', view);
            for (const [key, value] of Object.entries(settings)) set(key, value);
            // HTTP builds load view-specific JSON on first selection. Await
            // that boundary before asking the export facade for its geometry.
            await app.switchView(view);
            return app.getGeometryJSON();
          };
          const lines = (text, prefix) => text?.split('\n').filter(line => line.startsWith(prefix)).length;
          const svgInfo = text => {
            const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
            return {
              valid: doc.documentElement.localName === 'svg' && !doc.querySelector('parsererror'),
              roots: [...doc.querySelectorAll('title')].filter(node => node.textContent.startsWith('E8 root ')).length,
              circles: doc.querySelectorAll('circle').length,
              petrie: doc.querySelectorAll('polyline').length,
            };
          };
          try {
            const cube = await select('platonic', { shape: 'cube', shapeTwist: 0, shapeSpike: 0, shapeJitter: 0 });
            const cubeObj = app.getCurrentOBJ();
            const result = {
              cube: { kind: cube.kind, dimension: cube.dimension, vertices: cube.verts.length,
                edges: cube.edges.length, objVertices: lines(cubeObj, 'v '), objFaces: lines(cubeObj, 'f '),
                namedObjMatches: app.getOBJ('cube') === cubeObj, svg: svgInfo(app.getCurrentSVG()) },
            };
            for (const view of ['bloom', 'e8coxeter', 'raymarched']) {
              const geometry = await select(view);
              result[view] = { kind: geometry.kind, dimension: geometry.dimension,
                count: geometry.roots8d.length, objVertices: lines(app.getCurrentOBJ(), 'v ') };
            }
            await select('e8coxeter', { showPetrie: true });
            result.e8Svg = svgInfo(app.getCurrentSVG());
            result.legacyE8Svg = svgInfo(app.getE8Svg());
            const dynkin = await select('dynkin', { dynkin: 'E8' });
            result.dynkin = { kind: dynkin.kind, rank: dynkin.rank, nodes: dynkin.nodes.length,
              edges: dynkin.edges.length, objVertices: lines(app.getCurrentOBJ(), 'v '),
              objEdges: lines(app.getCurrentOBJ(), 'l '), svg: svgInfo(app.getCurrentSVG()) };
            const polytope = await select('polytope', { poly4d: '600cell', polyProjectionVersion: 2 });
            const polytopeObj = app.getCurrentOBJ();
            result.polytope = { kind: polytope.kind, dimension: polytope.dimension,
              vertices: polytope.verts.length, edges: polytope.edges.length,
              objVertices: lines(polytopeObj, 'v '), objHasFaces: lines(polytopeObj, 'f ') > 0,
              svgValid: svgInfo(app.getCurrentSVG()).valid };
            const roots = await select('rootlab', { rootSystem: 'G2' });
            result.rootlab = { kind: roots.kind, rank: roots.rank,
              count: roots.roots.length, coxeterNumber: roots.coxeterNumber };
            const tiling = await select('tiling', { tilingSystem: 'H2', tilingDensity: 5 });
            result.tiling = { kind: tiling.kind, name: tiling.name, families: tiling.familyCount,
              tiles: tiling.tiles.length, edges: tiling.edges.length };
            return result;
          } finally {
            for (const [key, value] of Object.entries(saved)) set(key, value);
            await app.switchView(saved.view);
          }
        }"""
    )
    expected = {
        "cube": {"kind": "polyhedron", "dimension": 3, "vertices": 8, "edges": 12,
                 "objVertices": 8, "objFaces": 12, "namedObjMatches": True,
                 "svg": {"valid": True, "roots": 0, "circles": 8, "petrie": 0}},
        "e8Svg": {"valid": True, "roots": 240, "circles": 248, "petrie": 1},
        "legacyE8Svg": {"valid": True, "roots": 240, "circles": 248, "petrie": 1},
        "dynkin": {"kind": "dynkin-diagram", "rank": 8, "nodes": 8, "edges": 7,
                   "objVertices": 8, "objEdges": 7,
                   "svg": {"valid": True, "roots": 0, "circles": 8, "petrie": 0}},
        "polytope": {"kind": "4d-polytope", "dimension": 4, "vertices": 120,
                     "edges": 720, "objVertices": 120, "objHasFaces": True, "svgValid": True},
        "rootlab": {"kind": "rank-2-root-system", "rank": 2, "count": 12, "coxeterNumber": 6},
        "tiling": {"kind": "coxeter-multigrid-tiling", "name": "H2", "families": 5,
                   "tiles": 702, "edges": 1459},
    }
    for view in ["bloom", "e8coxeter", "raymarched"]:
        expected[view] = {"kind": "e8-root-system", "dimension": 8, "count": 240, "objVertices": 240}
    if exports != expected:
        differences = {
            view: {"expected": expected.get(view), "actual": exports.get(view)}
            for view in expected.keys() | exports.keys()
            if expected.get(view) != exports.get(view)
        }
        fail(f"{label} geometry export integration diverged: {differences}")
    assert_clean_browser_errors(page_errors, console_errors, label)


def smoke_dev(browser, base_url: str, *, viewport: dict[str, int] | None = None, label: str = "dev") -> None:
    page, page_errors, console_errors = open_checked_page(browser, base_url + "/index.html", label=label, viewport=viewport)
    assert_layout_accessibility(page, label, 24)
    capture_visual_evidence(page, "desktop-1400x900")
    exercise_build_parity(page, page_errors, console_errors, label)
    for view in VIEWS:
        page.evaluate("(view) => window.__app.switchView(view)", view)
        page.wait_for_timeout(900)
        state = page.evaluate("() => ({ view: window.__app.params.view, name: window.__app.currentView?.name })")
        if state["view"] != view:
            fail(f"View switch failed for {view}: {state}")
        assert_canvas_nonblank(page)

    # Platonic solids should read as clean faces and edges. A previous renderer
    # layered InstancedMesh spheres and shader Points over every vertex.
    page.evaluate("() => window.__app.switchView('platonic')")
    page.wait_for_timeout(300)
    platonic_markers = page.evaluate(
        """() => {
          const counts = { instancedMeshes: 0, points: 0, visiblePoints: 0 };
          window.__app.currentView?.object3d?.traverse((object) => {
            if (object.isInstancedMesh) counts.instancedMeshes += 1;
            if (object.isPoints) {
              counts.points += 1;
              if (object.visible) counts.visiblePoints += 1;
            }
          });
          return counts;
        }"""
    )
    if platonic_markers != {"instancedMeshes": 0, "points": 1, "visiblePoints": 0}:
        fail(f"Platonic vertex markers returned: {platonic_markers}")

    # Repeated transitions catch resource/material accumulation and ensure the
    # frame circuit breaker is reset for each newly-created view instance.
    before_errors = page.evaluate("window.__app.runtimeErrors.length")
    for _cycle in range(2):
        for view in VIEWS:
            page.evaluate("(view) => window.__app.switchView(view)", view)
            page.wait_for_timeout(120)
    stress_state = page.evaluate(
        """() => ({
          view: window.__app.params.view,
          health: window.__app.frameHealth,
          resources: window.__app.activeResourceCount,
          errors: window.__app.runtimeErrors.length,
          fxMaterials: window.__app.fxRuntime?.fxMaterials?.size ?? 0,
        })"""
    )
    if stress_state["health"]["tripped"] or stress_state["health"]["viewId"] != stress_state["view"]:
        fail(f"Frame health did not settle after view-switch stress: {stress_state}")
    if stress_state["errors"] != before_errors:
        fail(f"Runtime errors increased during view-switch stress: {before_errors} -> {stress_state}")
    if stress_state["resources"] < 0 or stress_state["fxMaterials"] > 200:
        fail(f"Resource counts did not settle after view-switch stress: {stress_state}")

    page.evaluate(
        """() => {
          window.__app.switchView('e8coxeter');
          window.__app.params.e8ViewMode = 'coxeter';
          window.__app.params.autoRotate = false;
          window.__app.params.showAmbient = false;
        }"""
    )
    page.mouse.move(700, 450)
    page.mouse.click(700, 450)
    page.wait_for_timeout(500)

    # Start from a palette outside the sunset cycle and use the public setter,
    # which resets the cycle clock. The old direct param write could land on a
    # cycle position already matching the current palette and flake in CI.
    page.evaluate("""() => {
      window.__app.setPalette('mono');
      window.__app.setParam('shiftSpeed', 4);
      window.__app.setShiftMode('sunset');
    }""")
    try:
        page.wait_for_function("() => window.__app.params.palette !== 'mono'", timeout=3000)
    except Exception as exc:
        fail(f"Color shift did not change palette: {exc}")
    page.evaluate("window.__app.setShiftMode('static')")

    try:
        export_contracts = page.evaluate(
            """() => {
          const svg = window.__app.getE8Svg();
          const obj = window.__app.getOBJ('cube');
          window.__app.switchView('e8coxeter');
          const geometry = window.__app.getGeometryJSON();
          const postcard = window.__app.getPostcardPreviewInfo();
          const png = window.__app.renderer.domElement.toDataURL('image/png');
          return {
            svgStart: svg?.slice(0, 100),
            svgHasClosingTag: svg?.trim().endsWith('</svg>'),
            objVertices: obj?.split('\\n').filter(line => line.startsWith('v ')).length,
            objFaces: obj?.split('\\n').filter(line => line.startsWith('f ')).length,
            geometryKind: geometry?.kind,
            geometryDimension: geometry?.dimension,
            geometryCount: geometry?.roots8d?.length,
            postcard,
            pngPrefix: png?.slice(0, 22),
          };
            }"""
        )
    except Exception as exc:
        fail(f"Export contract script failed: {exc}")
    if not export_contracts["svgStart"].lstrip().startswith("<svg") or not export_contracts["svgHasClosingTag"]:
        fail(f"SVG export contract failed: {export_contracts}")
    if export_contracts["objVertices"] != 8 or not export_contracts["objFaces"]:
        fail(f"OBJ export contract failed: {export_contracts}")
    if (export_contracts["geometryKind"] != "e8-root-system"
            or export_contracts["geometryDimension"] != 8
            or export_contracts["geometryCount"] != 240):
        fail(f"Geometry JSON export contract failed: {export_contracts}")
    if export_contracts["postcard"] != {"width": 1080, "height": 1920}:
        fail(f"Postcard export contract failed: {export_contracts}")
    if export_contracts["pngPrefix"] != "data:image/png;base64,":
        fail(f"PNG export contract failed: {export_contracts}")

    try:
        quality_background = page.evaluate(
            """() => {
          window.__app.setMobileQuality('low');
          window.__app.setBgMode('quantum');
          const low = {
            quality: window.__app.params.mobileQuality,
            mode: window.__app.params.bgMode,
            rendered: window.__app.bgRuntime?.mode,
          };
          window.__app.setMobileQuality('high');
          const high = {
            quality: window.__app.params.mobileQuality,
            mode: window.__app.params.bgMode,
            rendered: window.__app.bgRuntime?.mode,
          };
          window.__app.setBgMode('void');
          return { low, high };
            }"""
        )
    except Exception as exc:
        fail(f"Background quality script failed: {exc}")
    if quality_background != {
        "low": {"quality": "low", "mode": "quantum", "rendered": "void"},
        "high": {"quality": "high", "mode": "quantum", "rendered": "quantum"},
    }:
        fail(f"Background quality policy failed: {quality_background}")

    page.evaluate("window.__app.switchView('raymarched')")
    removed_sdf_effects = page.evaluate("""() => {
      const material = window.__app.currentView.object3d.material;
      return {
        acesButton: document.querySelectorAll('[data-act="toggleSDFToneMap"]').length,
        shadowButton: document.querySelectorAll('[data-act="toggleSDFColoredShadow"]').length,
        toneUniform: Object.hasOwn(material.uniforms, 'uToneMap'),
        shadowUniform: Object.hasOwn(material.uniforms, 'uColoredShadow'),
      };
    }""")
    if removed_sdf_effects != {"acesButton": 0, "shadowButton": 0, "toneUniform": False, "shadowUniform": False}:
        fail(f"Removed SDF effect contract failed: {removed_sdf_effects}")
    sdf_quality = page.evaluate("""() => {
      const before = window.__app.currentView.object3d.material;
      const initial = { ...before.userData.sdfQuality };
      window.__app.setMobileQuality('low');
      const lowMaterial = window.__app.currentView.object3d.material;
      const low = { ...lowMaterial.userData.sdfQuality };
      window.__app.setMobileQuality('high');
      const restoredMaterial = window.__app.currentView.object3d.material;
      const restored = { ...restoredMaterial.userData.sdfQuality };
      return {
        initial,
        low,
        restored,
        qualityButtons: document.querySelectorAll('[data-act="setMobileQuality"]').length,
        rebuiltForLow: before.uuid !== lowMaterial.uuid,
        rebuiltForRestore: lowMaterial.uuid !== restoredMaterial.uuid,
      };
    }""")
    for name in ["initial", "low", "restored"]:
        profile = sdf_quality[name]
        if (profile["ringCount"] != 8
                or profile["representedRoots"] != 240
                or profile["sampledRootsPerSdf"] > 40):
            fail(f"SDF compact-ring quality contract failed: {sdf_quality}")
    if (sdf_quality["low"]["tier"] != "low"
            or sdf_quality["low"]["sampledRootsPerSdf"] != 8):
        fail(f"SDF low-quality budget failed: {sdf_quality}")
    if not sdf_quality["rebuiltForLow"] or not sdf_quality["rebuiltForRestore"]:
        fail(f"SDF quality change did not rebuild the fixed-budget shader: {sdf_quality}")
    if sdf_quality["qualityButtons"] != 3:
        fail(f"Global quality controls are not available in the panel: {sdf_quality}")

    sdf_environment_contract = page.evaluate("""async () => {
      const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
      const sampleCorners = () => {
        const canvas = document.querySelector('canvas');
        const copy = document.createElement('canvas');
        copy.width = 120;
        copy.height = 80;
        const ctx = copy.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(canvas, 0, 0, copy.width, copy.height);
        const data = ctx.getImageData(0, 0, copy.width, copy.height).data;
        const points = [[6, 6], [114, 6], [6, 74], [114, 74]];
        return points.map(([x, y]) => {
          const i = (y * copy.width + x) * 4;
          return [data[i], data[i + 1], data[i + 2]];
        });
      };
      window.__app.setMobileQuality('high');
      window.__app.setParam('showAmbient', false);
      window.__app.setBgMode('void');
      await frame(); await frame();
      const voidCorners = sampleCorners();
      const result = {};
      for (const mode of ['starfield', 'aurora', 'cosmos', 'mandala', 'plasma', 'quantum', 'tide', 'ember', 'eclipse', 'prism', 'vortex']) {
        window.__app.setBgMode(mode);
        await frame(); await frame();
        result[mode] = {
          selected: window.__app.params.bgMode,
          mesh: window.__app.scene.getObjectByName(`bg-${mode}`)?.name || '',
          corners: sampleCorners(),
        };
      }
      window.__app.setBgMode('void');
      return { transparent: window.__app.currentView.object3d.material.transparent, voidCorners, result };
    }""")
    if not sdf_environment_contract["transparent"]:
        fail(f"SDF must leave missed rays transparent for environments: {sdf_environment_contract}")
    for mode, environment in sdf_environment_contract["result"].items():
        if environment["selected"] != mode or environment["mesh"] != f"bg-{mode}":
            fail(f"SDF environment selection did not activate {mode}: {sdf_environment_contract}")
        if environment["corners"] == sdf_environment_contract["voidCorners"]:
            fail(f"SDF environment {mode} did not alter visible background pixels: {sdf_environment_contract}")

    sdf_effect_contract = page.evaluate("""async () => {
      const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
      window.__app.setParam('showAmbient', false);
      window.__app.setBgMode('void');
      window.__app.setParam('fxIntensity', 1);
      window.__app.setFX('glow');
      await frame();
      const material = window.__app.currentView.object3d.material;
      const sceneWorkspace = {
        tabs: document.querySelectorAll('.ps-mode-tabs button').length,
        tabLabels: [...document.querySelectorAll('.ps-mode-tabs button')].map(button => button.textContent.trim()),
        viewSections: document.querySelectorAll('[data-section="view"]').length,
        styleSections: document.querySelectorAll('[data-section="style"]').length,
        learnSections: document.querySelectorAll('[data-section="learn"]').length,
        searchFields: document.querySelectorAll('#ps-search').length,
        welcomeCards: document.querySelectorAll('#welcome-card').length,
        footerActions: [...document.querySelectorAll('.panel-footer [data-act]')]
          .map(button => button.dataset.act),
        sdfSurfaceControls: ['sdfBloom', 'sdfAniso', 'sdfEdges']
          .filter(param => document.querySelector(`[data-param="${param}"]`)).length,
      };
      window.__app.setPanelMode('style');
      const styleSubtitles = [...document.querySelectorAll('[data-section="style"] .ps-subtitle')]
        .map(title => title.textContent.trim());
      const styleWorkspace = {
        viewSections: document.querySelectorAll('[data-section="view"]').length,
        styleSections: document.querySelectorAll('[data-section="style"]').length,
        learnSections: document.querySelectorAll('[data-section="learn"]').length,
        title: document.querySelector('[data-section="style"] .ps-title')?.textContent.trim(),
        subtitles: styleSubtitles,
        paletteSwatches: document.querySelectorAll('[data-section="style"] .swatch[data-act="setPalette"]').length,
        palettePresetCount: Object.keys(window.PALETTE_PRESETS || {}).length,
        paletteExpandCount: document.querySelectorAll('[data-panel-act="togglePaletteExpanded"]').length,
        paletteExpanded: document.querySelector('[data-panel-act="togglePaletteExpanded"]')?.getAttribute('aria-expanded'),
        paletteGroupLabels: document.querySelectorAll('[data-section="style"] .palette-group-label').length,
        advancedToggles: document.querySelectorAll('[data-act="toggleAdvancedStyle"]').length,
        environmentHeadings: styleSubtitles.filter(title => title === 'Environment').length,
        backgroundButtons: document.querySelectorAll('[data-section="style"] [data-act="setBgMode"]').length,
      };
      const basicModes = [...document.querySelectorAll('.look-card[data-act="setFX"]')]
        .map(button => button.dataset.arg);
      const catalogModes = [...document.querySelectorAll('.fx-catalog-item[data-act="setFX"]')]
        .map(button => button.dataset.arg);
      const catalogDisabled = [...document.querySelectorAll('.fx-catalog-item:disabled')]
        .map(button => button.dataset.arg);
      window.__app.setPanelMode('learn');
      const learnWorkspace = {
        viewSections: document.querySelectorAll('[data-section="view"]').length,
        styleSections: document.querySelectorAll('[data-section="style"]').length,
        learnSections: document.querySelectorAll('[data-section="learn"]').length,
        firstSection: document.getElementById('ps-body')?.firstElementChild?.dataset.section,
        orientationCards: document.querySelectorAll('[data-learn-orientation]').length,
        orientationText: document.querySelector('[data-learn-orientation]')?.textContent || '',
        factCount: document.querySelectorAll('.learn-fact-strip > div').length,
        pathCount: document.querySelectorAll('[data-learn-paths] .learn-path-card').length,
        learningCenterLaunches: document.querySelectorAll('.learning-center-launch[data-act="openLearningCenter"]').length,
        learningCenterLabel: document.querySelector('.learning-center-launch span')?.textContent,
        referenceCount: document.querySelectorAll('.learn-reference-grid button').length,
        disclosureCount: document.querySelectorAll('[data-learn-disclosure]').length,
      };
      window.__app.setPanelMode('scene');

      // Freeze view uniforms so a pixel delta can only come from changing the
      // selected effect, not camera drift or the SDF's ambient animation.
      window.__app.params.paused = true;
      await frame();
      const sample = () => {
        const canvas = document.querySelector('canvas');
        const copy = document.createElement('canvas');
        copy.width = 96;
        copy.height = 60;
        const ctx = copy.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(canvas, 0, 0, copy.width, copy.height);
        return ctx.getImageData(0, 0, copy.width, copy.height).data;
      };
      window.__app.setFX('none');
      await frame(); await frame();
      const baseline = sample();
      const pixelCount = baseline.length / 4;
      const visualDiffs = {};
      const uniformModes = {};
      for (const mode of ['glow', 'pulse', 'trail', 'chromatic', 'kaleidoscope', 'ripple',
                          'spiral', 'fog', 'heat', 'edge-glow', 'aura', 'voronoi',
                          'caustic', 'iridescent', 'flowfield', 'plasma', 'kaleido6',
                          'dof', 'nebula', 'wireframe', 'hologram', 'xray', 'crystal']) {
        window.__app.setFX(mode);
        await frame(); await frame();
        const pixels = sample();
        let total = 0;
        let changed = 0;
        for (let i = 0; i < pixels.length; i += 4) {
          const delta = Math.abs(pixels[i] - baseline[i])
            + Math.abs(pixels[i + 1] - baseline[i + 1])
            + Math.abs(pixels[i + 2] - baseline[i + 2]);
          total += delta;
          if (delta >= 12) changed++;
        }
        visualDiffs[mode] = {
          meanRgbDelta: total / pixelCount / 3,
          changed,
        };
        uniformModes[mode] = material.uniforms.uFXMode.value;
      }
      window.__app.params.paused = false;

      // Renderer switches are replacement selections: an effect must not
      // resurrect when returning to a view later.
      window.__app.setFX('glow');
      window.__app.switchView('e8coxeter');
      window.__app.setFX('plasma');
      window.__app.switchView('raymarched');
      const restoredSdf = window.__app.params.fxMode;
      window.__app.switchView('e8coxeter');
      const restoredPoints = window.__app.params.fxMode;
      window.__app.switchView('raymarched');
      return {
        hasModeUniform: Object.hasOwn(material.uniforms, 'uFXMode'),
        hasIntensityUniform: Object.hasOwn(material.uniforms, 'uFXIntensity'),
        trackedMaterials: window.__app.fxRuntime.fxMaterials.size,
        materialModes: material.userData.effectModes,
        basicModes,
        catalogModes,
        catalogDisabled,
        visualDiffs,
        uniformModes,
        restoredSdf,
        restoredPoints,
        sceneWorkspace,
        styleWorkspace,
        learnWorkspace,
      };
    }""")
    expected_sdf_modes = FX_MODES
    expected_basic_modes = ["none", "glow", "iridescent", "pulse", "xray", "hologram"]
    if (not sdf_effect_contract["hasModeUniform"]
            or not sdf_effect_contract["hasIntensityUniform"]
            or sdf_effect_contract["trackedMaterials"] != 1
            or sdf_effect_contract["materialModes"] != expected_sdf_modes
            or sdf_effect_contract["basicModes"] != expected_basic_modes
            or sdf_effect_contract["catalogModes"] != expected_sdf_modes
            or sdf_effect_contract["catalogDisabled"]):
        fail(f"SDF effect capability/UI contract failed: {sdf_effect_contract}")
    scene_workspace = sdf_effect_contract["sceneWorkspace"]
    style_workspace = sdf_effect_contract["styleWorkspace"]
    learn_workspace = sdf_effect_contract["learnWorkspace"]
    if (scene_workspace["tabs"] != 3
            or scene_workspace["tabLabels"] != ["View", "Visuals", "Learn"]
            or scene_workspace["viewSections"] != 1
            or scene_workspace["styleSections"] != 0
            or scene_workspace["learnSections"] != 0
            or scene_workspace["searchFields"] != 0
            or scene_workspace["welcomeCards"] != 0
            or scene_workspace["footerActions"] != [
                "resetConfig", "surprise", "shareSnapshot", "sharePage",
                "togglePresentationMode", "openVideoExport", "togglePerf",
                "toggleCommandPalette", "copyDiagnostics", "openCheatsheet", "openModelExport", "startQuickStart"
            ]
            or scene_workspace["sdfSurfaceControls"] != 3
            or style_workspace["viewSections"] != 0
            or style_workspace["styleSections"] != 1
            or style_workspace["learnSections"] != 0
            or style_workspace["title"] != "Visuals"
            or style_workspace["paletteSwatches"] != 18
            or style_workspace["palettePresetCount"] != 45
            or style_workspace["paletteExpandCount"] != 1
            or style_workspace["paletteExpanded"] != "false"
            or style_workspace["paletteGroupLabels"] != 0
            or style_workspace["advancedToggles"] != 0
            or style_workspace["environmentHeadings"] != 0
            or style_workspace["backgroundButtons"] < 6
            or learn_workspace["viewSections"] != 0
            or learn_workspace["styleSections"] != 0
            or learn_workspace["learnSections"] != 1
            or learn_workspace["firstSection"] != "learn"
            or learn_workspace["orientationCards"] != 1
            or learn_workspace["factCount"] != 3
            or learn_workspace["pathCount"] != 1
            or learn_workspace["learningCenterLaunches"] != 1
            or learn_workspace["learningCenterLabel"] != "Open Learning Center"
            or learn_workspace["referenceCount"] != 3
            or learn_workspace["disclosureCount"] != 2
            or "240 root vectors" not in learn_workspace["orientationText"]
            or "eight concentric rings" not in learn_workspace["orientationText"]):
        fail(f"View/Visuals/Learn workspace contract failed: {sdf_effect_contract}")
    visual_order = style_workspace["subtitles"]
    expected_order = ["Background", "Palette", "Color shift", "Effects", "Quick looks", "Interface theme"]
    try:
        positions = [visual_order.index(label) for label in expected_order]
    except ValueError:
        fail(f"Visuals hierarchy is missing a required group: {style_workspace}")
    if positions != sorted(positions):
        fail(f"Visuals hierarchy has the wrong order: {style_workspace}")
    workspace_navigation_contract = page.evaluate("""() => {
      window.__app.switchView('e8coxeter');
      window.__app.setPanelMode('scene');
      // Open the secondary groups so the View workspace is intentionally
      // scrollable even after the compact desktop hierarchy redesign.
      for (const details of document.querySelectorAll('[data-panel-disclosure="camera-motion"], [data-panel-disclosure="e8-explore"]')) {
        details.open = true;
        details.dispatchEvent(new Event('toggle', { bubbles: true }));
      }
      let body = document.getElementById('ps-body');
      body.scrollTop = 40;
      const sceneTop = body.scrollTop;
      window.__app.setPanelMode('style');
      body = document.getElementById('ps-body');
      const styleInitialTop = body.scrollTop;
      body.scrollTop = 90;
      const styleTop = body.scrollTop;
      window.__app.setPanelMode('scene');
      const restoredSceneTop = document.getElementById('ps-body').scrollTop;
      window.__app.setPanelMode('style');
      const restoredStyleTop = document.getElementById('ps-body').scrollTop;
      window.__app.setPanelMode('scene');
      const selectedTabs = [...document.querySelectorAll('.ps-mode-tabs [role="tab"]')]
        .filter(tab => tab.getAttribute('aria-selected') === 'true');
      const pressedViews = [...document.querySelectorAll('.ps-view-switch button[aria-pressed="true"]')];
      const viewChildren = [...document.querySelector('[data-section="view"]').children];
      const viewSwitcherIndex = viewChildren.findIndex(child => child.classList.contains('ps-view-switch'));
      const galleryIndex = viewChildren.findIndex(child =>
        child.classList.contains('ps-subtitle') && child.textContent.trim() === 'Gallery');
      const overlayStructureActions = [...document.querySelectorAll('.overlay-structure-grid .overlay-option')]
        .map(button => button.dataset.act);
      const overlayExplorerActions = [...document.querySelectorAll('.overlay-explorer-grid .overlay-option')]
        .map(button => button.dataset.act);
      return { sceneTop, styleTop, styleInitialTop, restoredSceneTop, restoredStyleTop,
        searchCount: document.querySelectorAll('#ps-search').length,
        selectedTabCount: selectedTabs.length, selectedTab: selectedTabs[0]?.dataset.arg,
        pressedViewCount: pressedViews.length,
        galleryDirectlyUnderView: galleryIndex === viewSwitcherIndex + 1,
        galleryNavCount: document.querySelectorAll('[data-section="view"] .gallery-nav').length,
        galleryBrowseCount: document.querySelectorAll('[data-section="view"] .gallery-browse').length,
        overlayResetCount: document.querySelectorAll('[data-act="resetE8Overlays"]').length,
        overlayStructureActions,
        overlayExplorerActions };
    }""")
    if (workspace_navigation_contract["sceneTop"] <= 0
            or workspace_navigation_contract["styleTop"] <= 0
            or workspace_navigation_contract["styleInitialTop"] != 0
            or workspace_navigation_contract["restoredSceneTop"] != workspace_navigation_contract["sceneTop"]
            or workspace_navigation_contract["restoredStyleTop"] != workspace_navigation_contract["styleTop"]
            or workspace_navigation_contract["searchCount"] != 0
            or workspace_navigation_contract["selectedTabCount"] != 1
            or workspace_navigation_contract["selectedTab"] != "scene"
            or workspace_navigation_contract["pressedViewCount"] != 1
            or not workspace_navigation_contract["galleryDirectlyUnderView"]
            or workspace_navigation_contract["galleryNavCount"] != 1
            or workspace_navigation_contract["galleryBrowseCount"] != 1
            or workspace_navigation_contract["overlayResetCount"] != 1
            or workspace_navigation_contract["overlayStructureActions"] != ["toggleRings", "toggleEdges", "togglePetrie"]
            or workspace_navigation_contract["overlayExplorerActions"] != ["toggleRootDiffusion", "toggleWeylMirrors", "toggleE8Twin600", "toggleProjectionAuto"]):
        fail(f"Workspace navigation state leaked: {workspace_navigation_contract}")
    page.evaluate("document.querySelector('.overlay-title')?.scrollIntoView({ block: 'start' })")
    page.wait_for_timeout(150)
    capture_visual_evidence(page, "overlays-workspace-desktop")
    page.evaluate("window.__app.setPanelMode('style')")
    page.wait_for_timeout(150)
    capture_visual_evidence(page, "visuals-workspace-desktop")
    page.evaluate("window.__app.setPanelMode('learn')")
    page.wait_for_timeout(150)
    capture_visual_evidence(page, "learn-workspace-desktop")
    progress_disclosure = page.locator('[data-learn-disclosure="progress"]')
    progress_disclosure.locator("summary").click()
    if not progress_disclosure.evaluate("element => element.open"):
        fail("Learn progress disclosure did not open")
    progress_disclosure.locator("summary").click()
    page.evaluate("window.__app.setPanelMode('scene')")
    if sdf_effect_contract["restoredSdf"] != "none" or sdf_effect_contract["restoredPoints"] != "none":
        fail(f"View switches leaked prior effects: {sdf_effect_contract}")
    for mode, visual in sdf_effect_contract["visualDiffs"].items():
        if visual["meanRgbDelta"] < 0.35 or visual["changed"] < 20:
            fail(f"SDF effect {mode} did not visibly change pixels: {sdf_effect_contract}")
    export_contract = page.evaluate("""() => {
      const formats = {};
      for (const view of ['bloom', 'platonic', 'e8coxeter', 'quasicrystal', 'polytope', 'raymarched', 'rootlab', 'tiling', 'dynkin']) {
        window.__app.switchView(view);
        window.__app.setPanelMode('style');
        window.__app.setPanelMode(['platonic', 'polytope'].includes(view) ? 'scene' : 'style');
        window.__app.openModelExport();
        formats[view] = [...document.querySelectorAll('#learning-modal [data-file-format]')]
          .filter(button => button.getClientRects().length)
          .map(button => button.dataset.fileFormat);
        document.querySelector('#learning-modal [data-modal-close]').click();
      }
      window.__app.switchView('dynkin');
      window.__app.setDynkin('E8');
      const geometry = window.__app.getGeometryJSON();
      return {
        formats,
        dynkin: {
          kind: geometry?.kind,
          rank: geometry?.rank,
          nodes: geometry?.nodes?.length,
          obj: window.__app.getCurrentOBJ(),
          svg: window.__app.getCurrentSVG(),
        },
      };
    }""")
    expected_export_formats = {view: ['png','svg','obj','ply','csv','data'] + (['3mf','stl'] if view in ['platonic','polytope'] else [])
                               for view in ['bloom','platonic','e8coxeter','quasicrystal','polytope','raymarched','rootlab','tiling','dynkin']}
    if export_contract["formats"] != expected_export_formats:
        fail(f"View-aware export buttons drifted: {export_contract['formats']}")
    dynkin_export = export_contract["dynkin"]
    if (dynkin_export["kind"] != "dynkin-diagram" or dynkin_export["rank"] != 8
            or dynkin_export["nodes"] != 8 or "o dynkin_E8" not in dynkin_export["obj"]
            or "E8 Dynkin diagram" not in dynkin_export["svg"]):
        fail(f"Dynkin export contract failed: {dynkin_export}")

    root_lab = page.evaluate("""async () => {
      const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
      const sample = () => {
        const canvas = document.getElementById('canvas');
        const copy = document.createElement('canvas');
        copy.width = 96;
        copy.height = 60;
        const context = copy.getContext('2d', { willReadFrequently: true });
        context.drawImage(canvas, 0, 0, copy.width, copy.height);
        return context.getImageData(0, 0, copy.width, copy.height).data;
      };
      window.__app.switchView('rootlab');
      window.__app.setRootSystem('G2');
      window.__app.setPanelMode('scene');
      await frame(); await frame();
      const geometry = window.__app.getGeometryJSON();
      const scene = {
        activeSystem: window.__app.params.rootSystem,
        selectedButtons: document.querySelectorAll('[data-act="setRootSystem"][aria-pressed="true"]').length,
        toggleButtons: document.querySelectorAll('.root-lab-toggles button').length,
        factCells: document.querySelectorAll('.root-lab-readout > div').length,
        equation: document.querySelector('.root-lab-equation code')?.textContent,
        canvasLabel: document.getElementById('canvas')?.getAttribute('aria-label'),
        geometry: { kind: geometry?.kind, rootCount: geometry?.roots?.length, h: geometry?.coxeterNumber },
        polygons: window.__app.currentView.object3d.getObjectByName('RootPolygons')?.children.length,
        referenceChambers: window.__app.currentView.object3d.getObjectByName('RootChambers')?.children.filter(child => child.userData.referenceChamber).length,
        orbitMarker: window.__app.currentView.object3d.getObjectByName('CoxeterStepMarker')?.geometry?.type,
        tooltips: (() => {
          const data = window.__app.currentView.object3d.getObjectByName('RootPoints')?.userData?.tooltipData;
          return {
            count: data?.length || 0,
            first: data?.[0]?.html || '',
            simpleCount: (data || []).filter(item => item.html.includes('simple root')).length,
          };
        })(),
      };
      window.__app.params.paused = true;
      window.__app.setFX('none');
      await frame(); await frame();
      const baseline = sample();
      window.__app.setFX('plasma');
      await frame(); await frame();
      const effected = sample();
      let total = 0;
      let changed = 0;
      for (let i = 0; i < effected.length; i += 4) {
        const delta = Math.abs(effected[i] - baseline[i])
          + Math.abs(effected[i + 1] - baseline[i + 1])
          + Math.abs(effected[i + 2] - baseline[i + 2]);
        total += delta;
        if (delta >= 12) changed++;
      }
      const fxMaterials = [];
      window.__app.currentView.object3d.traverse(object => {
        const materials = Array.isArray(object.material) ? object.material : [object.material];
        for (const material of materials) {
          if (material?.uniforms?.uFXMode) fxMaterials.push(material.uniforms.uFXMode.value);
        }
      });
      scene.fx = {
        materialCount: fxMaterials.length,
        allPlasma: fxMaterials.length > 0 && fxMaterials.every(mode => mode === 16),
        meanRgbDelta: total / (baseline.length / 4) / 3,
        changed,
      };
      window.__app.setFX('none');
      window.__app.params.paused = false;
      window.__app.setPanelMode('learn');
      scene.matrixCells = document.querySelectorAll('[aria-label="G2 reflection matrix"] td').length;
      scene.summary = document.querySelector('.root-lab-info')?.textContent;
      scene.learnTitle = document.querySelector('[data-section="learn"] .curiosity-card .info-title')?.textContent;
      scene.learningCenter = document.querySelector('.learning-center-launch')?.textContent;
      return scene;
    }""")
    if (root_lab["activeSystem"] != "G2" or root_lab["selectedButtons"] != 1
            or root_lab["toggleButtons"] != 4 or root_lab["factCells"] != 4
            or root_lab["equation"] != "[2, -3] [-1, 2]"
            or root_lab["polygons"] != 3 or root_lab["referenceChambers"] != 1
            or root_lab["orbitMarker"] != "ShapeGeometry"
            or root_lab["tooltips"]["count"] != 12 or root_lab["tooltips"]["simpleCount"] != 2
            or "G₂ root #0" not in root_lab["tooltips"]["first"]
            or "opposite:" not in root_lab["tooltips"]["first"]
            or root_lab["fx"]["materialCount"] < 10 or not root_lab["fx"]["allPlasma"]
            or root_lab["fx"]["meanRgbDelta"] < 0.35 or root_lab["fx"]["changed"] < 20
            or root_lab["matrixCells"] != 4
            or "12 roots" not in (root_lab["summary"] or "")
            or "G2 Root System" not in (root_lab["canvasLabel"] or "")
            or root_lab["geometry"] != {"kind": "rank-2-root-system", "rootCount": 12, "h": 6}
            or root_lab["learnTitle"] != "From two reflections to a root system"
            or "Open Learning Center" not in (root_lab["learningCenter"] or "")
            or "Root systems from reflections" not in (root_lab["learningCenter"] or "")):
        fail(f"Root Lab desktop contract failed: {root_lab}")

    root_hover_target = page.evaluate("""() => {
      window.__app.setPanelMode('scene');
      window.__app.params.autoRotate = false;
      const points = window.__app.currentView.object3d.getObjectByName('RootPoints');
      const position = points.geometry.attributes.position;
      const world = points.position.clone().set(position.getX(0), position.getY(0), position.getZ(0));
      points.updateWorldMatrix(true, false);
      points.localToWorld(world);
      window.__app.camera.updateMatrixWorld();
      world.project(window.__app.camera);
      const rect = document.getElementById('canvas').getBoundingClientRect();
      return {
        x: rect.left + (world.x + 1) * rect.width / 2,
        y: rect.top + (1 - world.y) * rect.height / 2,
      };
    }""")
    page.mouse.move(root_hover_target["x"], root_hover_target["y"])
    page.wait_for_timeout(120)
    root_hover_tooltip = page.locator("#tooltip").evaluate("""element => ({
      visible: element.classList.contains('visible'),
      text: element.textContent,
    })""")
    if (not root_hover_tooltip["visible"] or "G₂ root #0" not in root_hover_tooltip["text"]
            or "simple root α1" not in root_hover_tooltip["text"]):
        fail(f"Root Lab hover tooltip failed: {root_hover_tooltip}")

    tiling_lab = page.evaluate("""async () => {
      const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
      window.__app.switchView('tiling');
      window.__app.setTilingSystem('H2');
      window.__app.setParam('tilingDensity', 5);
      window.__app.setParam('tilingRelief', 0.1);
      window.__app.setParam('tilingShowTiles', true);
      window.__app.setParam('tilingShowEdges', true);
      window.__app.setParam('tilingShowGrid', true);
      window.__app.setParam('tilingShowRoots', true);
      window.__app.setParam('tilingShowVertices', false);
      window.__app.setParam('tilingAnimate', true);
      window.__app.setPanelMode('scene');
      await frame(); await frame();
      const rootGuide = window.__app.currentView.object3d.getObjectByName('TilingRoots');
      const rootRotationBefore = rootGuide?.rotation.z;
      await new Promise(resolve => setTimeout(resolve, 180));
      await frame();
      const rootRotationAfter = rootGuide?.rotation.z;
      const geometry = window.__app.getGeometryJSON();
      const scene = {
        activeSystem: window.__app.params.tilingSystem,
        selectedButtons: document.querySelectorAll('[data-act="setTilingSystem"][aria-pressed="true"]').length,
        toggleButtons: document.querySelectorAll('.tiling-layer-toggles button').length,
        factCells: document.querySelectorAll('.tiling-readout > div').length,
        statusKeys: [...document.querySelectorAll('#ps-status .ps-status-key')].map(element => element.textContent.trim()),
        canvasLabel: document.getElementById('canvas')?.getAttribute('aria-label'),
        tilesVisible: window.__app.currentView.object3d.getObjectByName('TilingTiles')?.visible,
        edgesVisible: window.__app.currentView.object3d.getObjectByName('TilingEdges')?.visible,
        gridVisible: window.__app.currentView.object3d.getObjectByName('TilingGrid')?.visible,
        rootsVisible: window.__app.currentView.object3d.getObjectByName('TilingRoots')?.visible,
        verticesVisible: window.__app.currentView.object3d.getObjectByName('TilingVertices')?.visible,
        rootGuideStationary: rootRotationBefore === 0 && rootRotationAfter === 0,
        tooltipCount: window.__app.currentView.object3d.getObjectByName('TilingTooltipTargets')?.userData?.tooltipData?.length || 0,
        tooltipFirst: window.__app.currentView.object3d.getObjectByName('TilingTooltipTargets')?.userData?.tooltipData?.[0]?.html || '',
        geometry: {
          kind: geometry?.kind,
          tiles: geometry?.tiles?.length,
          edges: geometry?.edges?.length,
          families: geometry?.familyCount,
          order: geometry?.localSymmetryOrder,
          periodic: geometry?.periodic,
        },
      };
      window.__app.setFX('plasma');
      await frame(); await frame();
      const fxModes = [];
      window.__app.currentView.object3d.traverse(object => {
        const materials = Array.isArray(object.material) ? object.material : [object.material];
        for (const material of materials) {
          if (material?.uniforms?.uFXMode) fxModes.push(material.uniforms.uFXMode.value);
        }
      });
      scene.fxMaterialCount = fxModes.length;
      scene.allPlasma = fxModes.length > 0 && fxModes.every(mode => mode === 16);
      window.__app.setFX('none');
      window.__app.setPanelMode('learn');
      scene.learnTitle = document.querySelector('[data-section="learn"] .curiosity-card .info-title')?.textContent;
      scene.learningCenter = document.querySelector('.learning-center-launch')?.textContent;
      return scene;
    }""")
    if (tiling_lab["activeSystem"] != "H2" or tiling_lab["selectedButtons"] != 1
            or tiling_lab["toggleButtons"] != 6 or tiling_lab["factCells"] != 4
            or tiling_lab["statusKeys"][:2] != ["tiling", "H2"]
            or len(tiling_lab["statusKeys"]) != 3
            or not tiling_lab["tilesVisible"] or not tiling_lab["edgesVisible"]
            or not tiling_lab["gridVisible"] or not tiling_lab["rootsVisible"]
            or tiling_lab["verticesVisible"]
            or not tiling_lab["rootGuideStationary"]
            or tiling_lab["tooltipCount"] != 702
            or "H₂ tile #0" not in tiling_lab["tooltipFirst"]
            or "One multigrid crossing becomes one tile" not in tiling_lab["tooltipFirst"]
            or tiling_lab["geometry"] != {
                "kind": "coxeter-multigrid-tiling", "tiles": 702, "edges": 1459,
                "families": 5, "order": 10, "periodic": False,
            }
            or tiling_lab["fxMaterialCount"] < 4 or not tiling_lab["allPlasma"]
            or "Penrose pentagrid" not in (tiling_lab["canvasLabel"] or "")
            or tiling_lab["learnTitle"] != "Curiosity: crossings become tiles"
            or "Open Learning Center" not in (tiling_lab["learningCenter"] or "")
            or "From roots to quasicrystals" not in (tiling_lab["learningCenter"] or "")):
        fail(f"Tiling Lab desktop contract failed: {tiling_lab}")

    tiling_hover_target = page.evaluate("""() => {
      window.__app.setPanelMode('scene');
      window.__app.params.autoRotate = false;
      const points = window.__app.currentView.object3d.getObjectByName('TilingTooltipTargets');
      const position = points.geometry.attributes.position;
      const world = points.position.clone().set(position.getX(0), position.getY(0), position.getZ(0));
      points.updateWorldMatrix(true, false);
      points.localToWorld(world);
      window.__app.camera.updateMatrixWorld();
      world.project(window.__app.camera);
      const rect = document.getElementById('canvas').getBoundingClientRect();
      return {
        x: rect.left + (world.x + 1) * rect.width / 2,
        y: rect.top + (1 - world.y) * rect.height / 2,
      };
    }""")
    page.mouse.move(tiling_hover_target["x"], tiling_hover_target["y"])
    page.wait_for_timeout(120)
    tiling_hover_tooltip = page.locator("#tooltip").evaluate("""element => ({
      visible: element.classList.contains('visible'),
      text: element.textContent,
    })""")
    if (not tiling_hover_tooltip["visible"] or "H₂ tile #0" not in tiling_hover_tooltip["text"]
            or "One multigrid crossing becomes one tile" not in tiling_hover_tooltip["text"]):
        fail(f"Tiling Lab hover tooltip failed: {tiling_hover_tooltip}")

    dynkin_learn = page.evaluate("""() => {
      window.__app.switchView('dynkin');
      window.__app.setDynkin('E8');
      window.__app.setPanelMode('learn');
      const contextual = document.querySelector('[data-section="learn"] .curiosity-card');
      const generic = document.querySelector('[data-learn-orientation]');
      const learningCenter = document.querySelector('.learning-center-launch');
      return {
        contextualTitle: contextual?.querySelector('.info-title')?.textContent,
        contextualFirst: !!contextual && !!generic
          && contextual.getBoundingClientRect().top < generic.getBoundingClientRect().top,
        learningCenter: learningCenter?.querySelector('span')?.textContent,
        learningCenterFirst: !!learningCenter && !!contextual
          && learningCenter.getBoundingClientRect().top < contextual.getBoundingClientRect().top,
        guidedTourActions: document.querySelectorAll('[data-act="toggleTour"]').length,
        exploreE8Actions: document.querySelectorAll('[data-act="openE8Explorer"]').length,
        cartanCells: document.querySelectorAll('.dynkin-cartan td').length,
        canvasLabel: document.getElementById('canvas')?.getAttribute('aria-label'),
      };
    }""")
    if (dynkin_learn["contextualTitle"] != "Curiosity: a diagram is compressed geometry"
            or not dynkin_learn["contextualFirst"]
            or dynkin_learn["learningCenter"] != "Open Learning Center"
            or not dynkin_learn["learningCenterFirst"]
            or dynkin_learn["guidedTourActions"] != 0
            or dynkin_learn["exploreE8Actions"] != 0
            or dynkin_learn["cartanCells"] != 64
            or "E8 Dynkin Diagram" not in (dynkin_learn["canvasLabel"] or "")):
        fail(f"Contextual Dynkin Learn contract failed: {dynkin_learn}")
    page.locator('.learning-center-launch').click()
    page.wait_for_selector(".learning-center-dialog", timeout=5000)
    if not page.locator('.learning-home-hero').is_visible():
        fail('Learning Center did not open its question-led home')
    page.locator('.learning-home-actions button:not(.learning-home-primary)').click()
    if page.locator(".learning-center-content h2").text_content() != "Reading Dynkin diagrams":
        fail("Continue with this view did not open the mapped Dynkin lesson")
    page.click("[data-modal-close]")

    page.evaluate("window.__app.switchView('e8coxeter')")
    page.wait_for_timeout(300)

    share_contract = page.evaluate("""() => ({
      pageButtons: document.querySelectorAll('[data-act="sharePage"]').length,
      snapshotButtons: document.querySelectorAll('[data-act="shareSnapshot"]').length,
      url: window.__app.sharePage(),
    })""")
    if (share_contract["pageButtons"] != 1 or share_contract["snapshotButtons"] != 1
            or not share_contract["url"] or "#scene=v1." not in share_contract["url"]):
        fail(f"Hosted share/snapshot contract failed: {share_contract}")
    shared_scene = page.evaluate("""url => {
      const encoded = new URL(url).hash.slice('#scene=v1.'.length)
        .replaceAll('-', '+').replaceAll('_', '/');
      const padded = encoded + '='.repeat((4 - encoded.length % 4) % 4);
      return JSON.parse(decodeURIComponent(escape(atob(padded))));
    }""", share_contract["url"])
    if (shared_scene.get("view") != "e8coxeter"
            or not all(key in shared_scene for key in ["cameraDistance", "cameraRotation", "cameraPhi"])
            or "cameraBookmarks" in shared_scene or "layout" in shared_scene):
        fail(f"Share link did not contain a restorable, privacy-scoped scene: {shared_scene}")

    learning_open_ms = page.evaluate("""() => {
      const started = performance.now();
      window.__app.openLearningCenter();
      return performance.now() - started;
    }""")
    if learning_open_ms > 500:
        fail(f"Learning Center open performance budget exceeded: {learning_open_ms:.1f}ms > 500ms")
    page.wait_for_selector(".learning-center-dialog", timeout=5000)
    capture_visual_evidence(page, "learning-center-desktop")
    home = page.evaluate("""() => ({
      questions: document.querySelectorAll('.learning-home-question-grid button').length,
      paths: document.querySelectorAll('.learning-home-path').length,
      primary: document.querySelector('.learning-home-primary')?.dataset.learningLesson,
    })""")
    if home != {"questions": 3, "paths": 4, "primary": "why-five-solids"}:
        fail(f"Learning Center home failed: {home}")
    page.locator('.learning-home-question-grid [data-learning-lesson="meet-e8"]').click()
    learning_center = page.evaluate(
        """() => ({
          paths: document.querySelectorAll('.learning-path').length,
          lessons: document.querySelectorAll('[data-learning-lesson]').length,
          title: document.querySelector('.learning-center-content h2')?.textContent,
          answer: document.querySelector('.learning-answer p')?.textContent,
          sources: document.querySelectorAll('.learning-source-card').length,
          claim: document.querySelector('.learning-claim-note strong')?.textContent,
        })"""
    )
    if learning_center["paths"] != 4 or learning_center["lessons"] < 10 or learning_center["title"] != "What am I looking at?" or "two-dimensional shadow" not in learning_center["answer"] or learning_center["sources"] < 1 or learning_center["claim"] != "Established mathematics":
        fail(f"Learning Center initial curriculum failed: {learning_center}")
    page.evaluate("window.__app.openLearningCenter('why-five-solids')")
    why_five = page.evaluate("""() => ({
      title: document.querySelector('.learning-center-content h2')?.textContent,
      answer: document.querySelector('.learning-answer p')?.textContent,
      formula: document.querySelector('.learning-proof code')?.textContent,
      cases: document.querySelectorAll('.learning-proof-row:not(.learning-proof-head)').length,
      boundary: document.querySelector('.learning-proof-boundary')?.textContent,
      lessonDetails: document.querySelectorAll('.learning-center-content details').length,
      experimentExplanations: document.querySelectorAll('.learning-experiment-takeaway').length,
      experimentSteps: document.querySelectorAll('.learning-experiment-step').length,
      sourcesVisible: document.querySelector('.learning-more-body')?.getBoundingClientRect().height > 0,
      navigationLabels: [...document.querySelectorAll('.learning-lesson-nav button')].map(button => button.textContent.trim()),
      navigationMinHeight: Math.min(...[...document.querySelectorAll('.learning-lesson-nav button')].map(button => button.getBoundingClientRect().height)),
      navigationBeforeSources: !!(document.querySelector('.learning-lesson-nav')?.compareDocumentPosition(document.querySelector('.learning-more')) & Node.DOCUMENT_POSITION_FOLLOWING),
    })""")
    if why_five["title"] != "Why exactly five regular solids?" or "less than 360°" not in why_five["answer"] or why_five["formula"] != "(p − 2)(q − 2) < 4" or why_five["cases"] != 5 or "hexagons" not in why_five["boundary"] or why_five["lessonDetails"] < 5 or why_five["experimentExplanations"] != why_five["experimentSteps"] or why_five["sourcesVisible"] or why_five["navigationLabels"] != ["← Previous", "Finish lesson", "Next →"] or why_five["navigationMinHeight"] < 56 or not why_five["navigationBeforeSources"]:
        fail(f"Why-only-five answer and proof failed: {why_five}")
    page.locator('.learning-more-header').click()
    if not page.locator('.learning-source-card').first.is_visible():
        fail('Lesson sources did not open on request')
    page.evaluate("window.__app.resetView()")
    if page.locator("#learning-modal:not(.hidden)").count() or page.locator("#learning-experiment-coach").count():
        fail("Desktop Reset did not dismiss transient learning surfaces")
    page.evaluate("window.__app.openLearningCenter('mckay-bridge')")
    page.wait_for_selector(".learning-center-dialog", timeout=5000)
    lesson_navigation_ms = page.evaluate("""() => {
      const started = performance.now();
      document.querySelector('[data-learning-lesson="mckay-bridge"]')?.click();
      return performance.now() - started;
    }""")
    if lesson_navigation_ms > 250:
        fail(f"Learning Center navigation performance budget exceeded: {lesson_navigation_ms:.1f}ms > 250ms")
    mckay_lesson = page.evaluate(
        """() => ({
          title: document.querySelector('.learning-center-content h2')?.textContent,
          sources: document.querySelectorAll('.learning-source-card').length,
          readings: document.querySelectorAll('[data-learning-essay]').length,
          current: document.querySelector('.learning-lesson-link[aria-current="step"]')?.dataset.learningLesson,
          claim: document.querySelector('.learning-claim-note strong')?.textContent,
        })"""
    )
    if mckay_lesson != {"title": "McKay correspondence", "sources": 2, "readings": 3, "current": "mckay-bridge", "claim": "Interpretation"}:
        fail(f"Learning Center lesson navigation failed: {mckay_lesson}")
    page.click('[data-learning-complete="mckay-bridge"]')
    completed_lesson = page.evaluate(
        """() => ({
          stored: !!window.__app.progress.lessons?.['mckay-bridge'],
          label: document.querySelector('.learning-lesson-link[aria-current="step"] small')?.textContent,
          pressed: document.querySelector('[data-learning-complete="mckay-bridge"]')?.getAttribute('aria-pressed'),
        })"""
    )
    if completed_lesson != {"stored": True, "label": "✓ Done", "pressed": "true"}:
        fail(f"Learning Center completion persistence failed: {completed_lesson}")
    page.locator('.learning-more-header').click()
    page.click('[data-learning-essay="e8_mckay"]')
    page.wait_for_selector('.essay-panel', timeout=5000)
    essay_reader = page.evaluate("""() => ({
      title: document.querySelector('.essay-title')?.textContent,
      provenance: document.querySelectorAll('.essay-provenance').length,
      sourceLinks: document.querySelectorAll('.essay-panel a[href]').length,
    })""")
    if essay_reader != {"title": "The McKay correspondence", "provenance": 0, "sourceLinks": 0}:
        fail(f"Essay reader did not keep provenance in Learn: {essay_reader}")
    if page.locator('.essay-close').text_content().strip() != "Close reading" or page.locator('.essay-close').bounding_box()["height"] < 40:
        fail("Essay reader lacks an explicit close action")
    page.click('.essay-close')
    if page.locator('.essay-panel').count():
        fail("Explicit Close reading action did not dismiss the essay")
    page.evaluate("window.__app.openLearningCenter('mckay-bridge')")
    page.wait_for_selector('.learning-center-dialog', timeout=5000)
    page.click('[data-learning-open-view="e8coxeter"]')
    page.wait_for_timeout(300)
    if page.evaluate("window.__app.params.view") != "e8coxeter":
        fail("Learning Center visualization action did not activate E8 view")
    page.keyboard.press("l")
    page.wait_for_selector(".learning-center-dialog", timeout=5000)
    page.click('[data-modal-close]')

    exercise_gallery_reset(page, page_errors, console_errors, f"{label}-gallery-reset")
    context_loss = page.evaluate(
        """() => {
          const canvas = window.__app.renderer.domElement;
          const event = new Event('webglcontextlost', { cancelable: true });
          canvas.dispatchEvent(event);
          return {
            prevented: event.defaultPrevented,
            reducedMode: window.__app.params.reducedMode,
            quality: window.__app.params.mobileQuality,
            fallbackVisible: !document.getElementById('render-fallback')?.classList.contains('hidden'),
          };
        }"""
    )
    if context_loss != {"prevented": True, "reducedMode": True, "quality": "low", "fallbackVisible": True}:
        fail(f"WebGL context-loss recovery contract failed: {context_loss}")
    assert_clean_browser_errors(page_errors, console_errors, label)
    page.close()


def smoke_mobile(browser, base_url: str) -> None:
    page, page_errors, console_errors = open_checked_page(
        browser,
        base_url + "/index.html",
        label="dev-mobile",
        viewport={"width": 390, "height": 844},
    )
    assert_layout_accessibility(page, "dev-mobile", 40)
    capture_visual_evidence(page, "phone-390x844")
    page.evaluate("window.__app.switchView('e8coxeter')")
    page.wait_for_timeout(800)
    assert_canvas_nonblank(page)
    page.evaluate("window.__app.toggleCommandPalette()")
    page.wait_for_selector("[data-cmd-search]", timeout=5000)
    page.keyboard.type("svg")
    page.keyboard.press("Escape")
    page.evaluate("window.__app.togglePerf(); window.__app.togglePerf()")
    page.wait_for_timeout(300)
    assert_clean_browser_errors(page_errors, console_errors, "dev-mobile")
    page.close()


def exercise_scene_persistence(browser, base_url: str) -> None:
    page, page_errors, console_errors = open_checked_page(
        browser, base_url + "/index.html", label="scene-persistence"
    )
    pose = {"theta": -1.4, "phi": 0.42, "distance": 2.75}
    page.add_init_script(
        script=f"""
          const pose = {json.dumps(pose)};
          localStorage.setItem('e8_studio_config_v1', JSON.stringify({{
            view: 'dynkin', dynkin: 'E8', palette: 'rainbow',
            showAmbient: false,
            cameraRotation: pose.theta, cameraPhi: pose.phi,
            cameraDistance: pose.distance,
          }}));
        """,
    )
    page.reload(wait_until="commit")
    page.wait_for_function("() => !!(window.__app?.currentView && window.__app.startupMetrics?.firstFrameMs !== null)", timeout=30000)
    restored = page.evaluate("""() => ({
      view: window.__app.params.view,
      dynkin: window.__app.params.dynkin,
      theta: window.__app.params.cameraRotation,
      phi: window.__app.params.cameraPhi,
      distance: window.__app.params.cameraDistance,
      position: window.__app.camera.position.toArray(),
    })""")
    expected_position = [
        pose["distance"] * math.sin(pose["phi"]) * math.sin(pose["theta"]),
        pose["distance"] * math.cos(pose["phi"]),
        pose["distance"] * math.sin(pose["phi"]) * math.cos(pose["theta"]),
    ]
    if restored["view"] != "dynkin" or restored["dynkin"] != "E8":
        fail(f"Scene persistence restored the wrong model: {restored}")
    for key, expected in [("theta", pose["theta"]), ("phi", pose["phi"]), ("distance", pose["distance"])]:
        if abs(restored[key] - expected) > 1e-6:
            fail(f"Camera persistence lost {key}: {restored}")
    if any(abs(actual - expected) > 1e-5 for actual, expected in zip(restored["position"], expected_position)):
        fail(f"Camera persistence did not apply to the rendered camera: {restored}")
    canvas_label = page.locator("#canvas").get_attribute("aria-label") or ""
    if "E8 Dynkin Diagram" not in canvas_label:
        fail(f"Canvas accessibility label did not follow the restored model: {canvas_label}")
    assert_clean_browser_errors(page_errors, console_errors, "scene-persistence")
    page.close()


def exercise_weyl_chamber(page, page_errors: list[str], console_errors: list[str], label: str) -> None:
    page.evaluate("window.__app.applyGalleryPreset && window.__app.applyGalleryPreset('weyl-chamber')")
    page.wait_for_timeout(1800)
    assert_canvas_nonblank(page)
    state = page.evaluate("() => ({ view: window.__app.params.view, orbit: !!window.__app.params.weylOrbit })")
    if state.get("view") != "e8coxeter" or not state.get("orbit"):
        fail(f"{label} Weyl Chamber preset did not activate: {state}")
    assert_clean_browser_errors(page_errors, console_errors, label)


def exercise_gallery_reset(page, page_errors: list[str], console_errors: list[str], label: str) -> None:
    for preset in ["twin-600", "weyl-chamber", "subset-diff", "coxeter-rings"]:
        page.evaluate("(id) => window.__app.applyGalleryPreset(id)", preset)
        page.wait_for_timeout(450)
        assert_canvas_nonblank(page)
    state = page.evaluate(
        """() => ({
          galleryPreset: window.__app.params.galleryPreset,
          view: window.__app.params.view,
          e8ViewMode: window.__app.params.e8ViewMode,
          e8Twin600: window.__app.params.e8Twin600,
          rootHaloDepth: window.__app.params.rootHaloDepth,
          rootDiffusionSpeed: window.__app.params.rootDiffusionSpeed,
          weylOrbit: window.__app.params.weylOrbit,
          showWeylMirrors: window.__app.params.showWeylMirrors,
          showPetrie: window.__app.params.showPetrie,
          showEdges: window.__app.params.showEdges,
          cameraPath: window.__app.params.cameraPath,
        })"""
    )
    expected = {
        "galleryPreset": "coxeter-rings",
        "view": "e8coxeter",
        "e8ViewMode": "coxeter",
        "e8Twin600": False,
        "rootHaloDepth": 3,
        "weylOrbit": False,
        "showWeylMirrors": True,
        "showPetrie": True,
        "showEdges": False,
        "cameraPath": "coxeterOrbit",
    }
    for key, value in expected.items():
        if state.get(key) != value:
            fail(f"{label} leaked gallery state for {key}: expected {value!r}, got {state.get(key)!r}; state={state}")
    if abs(state.get("rootDiffusionSpeed", 0) - 1.25) > 1e-9:
        fail(f"{label} leaked rootDiffusionSpeed: {state}")
    assert_clean_browser_errors(page_errors, console_errors, label)


def smoke_browser() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        # Provide actionable guidance — multiple Python installs on the
        # system mean `python` on PATH often points at a venv without
        # playwright. (See the verification note in README.md.)
        sys_exe = sys.executable
        msg = (
            f"Playwright is required for browser smoke tests: {exc}\n"
            f"  Current Python: {sys_exe}\n"
            f"  Fix:\n"
            f"    pip install playwright\n"
            f"    python -m playwright install chromium\n"
            f"  Or run verifier from a Python that has playwright installed."
        )
        fail(msg)

    httpd, base_url = start_server()
    executable = find_chromium_executable()
    try:
        with sync_playwright() as p:
            launch_args = {"headless": True, "args": chromium_webgl_args()}
            if executable:
                launch_args["executable_path"] = executable
            browser = p.chromium.launch(**launch_args)
            try:
                smoke_dev(browser, base_url)
                exercise_scene_persistence(browser, base_url)
                tablet, tablet_page_errors, tablet_console_errors = open_checked_page(
                    browser, base_url + "/index.html", label="dev-tablet", viewport={"width": 900, "height": 800}
                )
                assert_layout_accessibility(tablet, "dev-tablet", 24)
                capture_visual_evidence(tablet, "tablet-900x800")
                assert_clean_browser_errors(tablet_page_errors, tablet_console_errors, "dev-tablet")
                tablet.close()
                smoke_mobile(browser, base_url)
                page, page_errors, console_errors = open_checked_page(browser, base_url + "/dist/index.html", label="dist-http")
                exercise_build_parity(page, page_errors, console_errors, "dist-http")
                exercise_weyl_chamber(page, page_errors, console_errors, "dist-http-weyl")
                exercise_gallery_reset(page, page_errors, console_errors, "dist-http-gallery-reset")
                page.close()
                page, page_errors, console_errors = open_checked_page(
                    browser, base_url + "/dist/web/index.html", label="web-dist-http"
                )
                exercise_build_parity(page, page_errors, console_errors, "web-dist-http")
                exercise_weyl_chamber(page, page_errors, console_errors, "web-dist-http-weyl")
                exercise_gallery_reset(page, page_errors, console_errors, "web-dist-http-gallery-reset")
                page.close()
                standalone = ROOT / "dist" / "e8-studio.html"
                if standalone.exists():
                    page, page_errors, console_errors = open_checked_page(
                        browser, standalone.resolve().as_uri(), label="standalone-file"
                    )
                    exercise_build_parity(page, page_errors, console_errors, "standalone-file")
                    exercise_weyl_chamber(page, page_errors, console_errors, "standalone-file-weyl")
                    page.close()
            finally:
                browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def write_summary(results: list[dict[str, object]]) -> None:
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    json_path = SUMMARY_DIR / "summary.json"
    html_path = SUMMARY_DIR / "summary.html"
    ok = all(item["status"] == "passed" for item in results)
    payload = {
        "ok": ok,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "results": results,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(str(item['name']))}</td>"
        f"<td class=\"{item['status']}\">{html.escape(str(item['status']))}</td>"
        f"<td>{item['seconds']:.2f}s</td>"
        f"<td>{html.escape(str(item.get('message', '')))}</td>"
        "</tr>"
        for item in results
    )
    html_path.write_text(
        f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>E8 Studio Verification Summary</title>
<style>
body{{font-family:system-ui,sans-serif;background:#07070c;color:#f4f1ea;margin:32px}}
table{{border-collapse:collapse;width:100%;max-width:960px}}
td,th{{border:1px solid #2a2a3a;padding:8px;text-align:left}}
.passed{{color:#7df9c8}}.failed{{color:#ff9550}}
</style>
<h1>Verification {"Passed" if ok else "Failed"}</h1>
<p>{html.escape(payload["generatedAt"])}</p>
<table><thead><tr><th>Check</th><th>Status</th><th>Time</th><th>Message</th></tr></thead><tbody>{rows}</tbody></table>
</html>
""",
        encoding="utf-8",
    )
    print(f"Summary: {json_path}")
    print(f"Report:  {html_path}")


def check_studio_ui() -> None:
    run([sys.executable, "scripts/test_startup_recovery.py", "--built"])
    run([sys.executable, "scripts/test_coxeter_stability.py"])
    run([sys.executable, "scripts/test_shape_controls.py"])
    run([sys.executable, "scripts/test_quick_start.py"])
    run([sys.executable, "scripts/test_studio_ui.py"])
    run([sys.executable, "scripts/test_learning_center.py"])
    run([sys.executable, "scripts/test_gallery_presets.py"])


def check_backgrounds() -> None:
    run([sys.executable, "scripts/smoke_bg.py"])
    run([sys.executable, "scripts/test_release_journey.py"])


def main() -> int:
    checks = [
        ("build", check_build),
        ("web build", check_web_build),
        ("dependency alignment", check_dependency_alignment),
        ("desktop standalone build", check_standalone_build),
        ("js syntax", check_js_syntax),
        ("lifecycle contracts", check_lifecycle_contracts),
        ("python syntax", check_python_syntax),
        ("packaging assets", check_packaging_assets),
        ("data invariants", check_data_invariants),
        ("palette registry", check_palette_registry),
        ("browser helper self-test", check_browser_failure_helper),
        ("browser smoke", smoke_browser),
        ("studio UI journeys", check_studio_ui),
        ("background rendering", check_backgrounds),
    ]
    results: list[dict[str, object]] = []
    for name, fn in checks:
        print(f"\n== {name} ==")
        started = time.perf_counter()
        try:
            fn()
        except Exception as exc:
            results.append({
                "name": name,
                "status": "failed",
                "seconds": time.perf_counter() - started,
                "message": str(exc),
            })
            write_summary(results)
            print(f"\nVERIFY FAILED: {exc}", file=sys.stderr)
            return 1
        results.append({
            "name": name,
            "status": "passed",
            "seconds": time.perf_counter() - started,
            "message": "",
        })
    write_summary(results)
    print("\nAll verification checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
