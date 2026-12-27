// persistence.js — save/restore user configuration across sessions
//
// Three ways to persist:
//   1. localStorage (auto-save on every param change, restore on next visit)
//   2. URL hash (shareable link: #config=<base64-json>)
//   3. Manual copy/paste (exportConfig() / importConfig() return strings)

const STORAGE_KEY = 'e8_studio_config_v1';

// Params we DO want to save (user preferences)
const PERSISTABLE = new Set([
  'view', 'shape', 'dynkin', 'poly4d', 'rootSystem', 'tilingSystem', 'palette', 'blendMode', 'colorBy', 'autoSliders',
  'quasiMode', 'quasiReach', 'quasiWindow', 'quasiPhason', 'quasiRelief',
  'quasiShowPoints', 'quasiPointHalos', 'quasiShowLinks', 'quasiShowGuide',
  'opacity', 'pointScale', 'showVertices', 'showFaces', 'rotationSpeed',
  'autoRotate', 'cameraOrbit', 'autoZoom', 'autoModel', 'showEdges', 'showRings', 'showPetrie',
  'showAmbient', 'ambientMotionExplicit', 'fxMode', 'fxByView', 'fxIntensity', 'autoFx', 'fxShiftInterval',
  'lightAmbient', 'lightKey', 'lightFill', 'lightAccent',
  // Pickup round 2 additions — all of these should persist across reloads
  'bgMode', 'bgIntensity', 'theme', 'layout',
  'bloomAmount', 'bloomAuto', 'bloomSpeed',
  'bloomMandelbox', 'bloomMandelboxScale', 'bloomMandelboxIters', 'bloomMandelboxMix',
  'h4TwinReveal', 'e8Twin600', 'cartanHighlight',
  'shiftMode', 'shiftSpeed',
  'morph4d', 'polyProjectionVersion', 'polyRotXY', 'polyRotZW', 'polyAutoRotate', 'polyRotationSpeed',
  'shapeTwist', 'shapeSpike', 'shapeJitter',
  'polyRotXZ', 'polyRotYW',  // Round 9: extra 4D rotation planes
  'polyRotXW', 'polyRotYZ',  // Round 10: complete all 6 planes of ℝ⁴
  'e8ViewMode', 'e8Spin', 'e8Tilt', 'e8Roll', 'e8AutoRotate',
  'e8MorphT', 'e8ProjectionAuto', 'rootDiffusion', 'rootHaloDepth',
  'rootDiffusionSpeed', 'showWeylMirrors', 'weylOrbit', 'weylOrbitFast',
  'rootShowMirrors', 'rootShowChambers', 'rootShowSimple', 'rootShowOrbit', 'rootOrbitSpeed',
  'tilingDensity', 'tilingRelief', 'tilingShowTiles', 'tilingShowEdges', 'tilingShowGrid',
  'tilingShowRoots', 'tilingShowVertices', 'tilingAnimate', 'tilingFlowSpeed',
  'showInspector', 'compareMode',
  'sdfSphereR', 'sdfBlend', 'sdfBloom', 'sdfAniso', 'sdfEdges',
  'seed',
  'cameraSpeed', 'cameraDistance', 'cameraRotation', 'cameraPhi', 'cameraPath', 'cameraMode',
  'cameraBookmarks', 'compareShape', 'rootSubset', 'presentationMode', 'teachingMode',
  'adaptivePixelRatio',
  'panelMode',
  'showStarfield', // legacy — kept for backward-compat reads
  'galleryPreset',
  'mobileQuality', 'reducedMode', 'firstVisualMode', 'activeUnlock',
  // Video export preferences (duration / resolution / fps) — remembered so a
  // re-open of the export modal shows the last choice.
  'clipDuration', 'clipResolution', 'clipFps', 'clipMotionScale',
]);
// Params we DON'T save (session-only).
// Bug fix 2026-06-25: 'intro' was previously listed in PERSISTABLE *and* SKIP
// (SKIP wins, so it never persisted) — a dead/confusing entry. Removed from
// PERSISTABLE above; kept here for clarity since loadConfig could otherwise
// restore a stale 'intro: false' from an older session's localStorage.
const SKIP = new Set(['intro', 'paused']);

// A scene link intentionally excludes device policy, local progress, panel
// layout, bookmarks, and other personal preferences. It contains only the
// state required to reconstruct what the sender is looking at.
const SHAREABLE = new Set([
  'view', 'shape', 'dynkin', 'poly4d', 'rootSystem', 'tilingSystem', 'palette', 'blendMode', 'colorBy', 'opacity',
  'quasiMode', 'quasiReach', 'quasiWindow', 'quasiPhason', 'quasiRelief',
  'quasiShowPoints', 'quasiPointHalos', 'quasiShowLinks', 'quasiShowGuide',
  'pointScale', 'showVertices', 'showFaces', 'showEdges', 'showRings', 'showPetrie',
  'rotationSpeed', 'autoRotate', 'cameraOrbit', 'autoZoom', 'autoModel', 'autoSliders',
  'showAmbient', 'ambientMotionExplicit', 'cameraSpeed', 'cameraDistance', 'cameraRotation', 'cameraPhi',
  'cameraPath', 'cameraMode',
  'fxMode', 'fxIntensity', 'autoFx', 'fxShiftInterval',
  'bgMode', 'bgIntensity', 'bloomAmount', 'bloomAuto', 'bloomSpeed',
  'bloomMandelbox', 'bloomMandelboxScale', 'bloomMandelboxIters', 'bloomMandelboxMix',
  'shiftMode', 'shiftSpeed', 'shapeTwist', 'shapeSpike', 'shapeJitter',
  'morph4d', 'polyProjectionVersion', 'polyRotXY', 'polyRotZW', 'polyRotXZ',
  'polyRotYW', 'polyRotXW', 'polyRotYZ', 'polyAutoRotate', 'polyRotationSpeed',
  'e8ViewMode', 'e8Spin', 'e8Tilt', 'e8Roll', 'e8AutoRotate', 'e8MorphT',
  'e8Twin600', 'e8ProjectionAuto', 'rootSubset', 'rootDiffusion', 'rootHaloDepth',
  'rootDiffusionSpeed', 'showWeylMirrors', 'weylOrbit', 'weylOrbitFast',
  'rootShowMirrors', 'rootShowChambers', 'rootShowSimple', 'rootShowOrbit', 'rootOrbitSpeed',
  'tilingDensity', 'tilingRelief', 'tilingShowTiles', 'tilingShowEdges', 'tilingShowGrid',
  'tilingShowRoots', 'tilingShowVertices', 'tilingAnimate', 'tilingFlowSpeed',
  'cartanHighlight', 'h4TwinReveal',
  'sdfSphereR', 'sdfBlend', 'sdfBloom', 'sdfAniso', 'sdfEdges',
  'lightAmbient', 'lightKey', 'lightFill', 'lightAccent', 'compareMode',
  'compareShape', 'seed',
]);

let saveTimer = null;
let pendingSave = null;
let onLoadCallback = null;

function writePendingSave() {
  const snapshot = pendingSave || {};
  pendingSave = null;
  saveTimer = null;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot));
  } catch (e) {
    console.warn('localStorage save failed:', e);
  }
}

function configSnapshot(params, allowList = PERSISTABLE) {
  const toSave = {};
  for (const k of Object.keys(params)) {
    if (!SKIP.has(k) && allowList.has(k)) toSave[k] = params[k];
  }
  return JSON.parse(JSON.stringify(toSave));
}

/** Save current params to localStorage, debounced unless explicitly immediate. */
export function saveConfig(params, { immediate = false } = {}) {
  if (typeof localStorage === 'undefined') return;
  pendingSave = configSnapshot(params);
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = null;
  if (immediate) {
    writePendingSave();
    return;
  }
  saveTimer = setTimeout(writePendingSave, 250);
}

/** Load saved config from localStorage. Returns null if none. */
export function loadConfig() {
  if (typeof localStorage === 'undefined') return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch (e) {
    console.warn('localStorage load failed:', e);
    return null;
  }
}

/** Clear saved config from localStorage. */
export function clearConfig() {
  if (typeof localStorage === 'undefined') return;
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = null;
  pendingSave = null;
  try { localStorage.removeItem(STORAGE_KEY); } catch {}
}

/** Export current params to a base64-encoded URL-safe string. */
export function exportConfig(params) {
  const toSave = configSnapshot(params);
  // JSON → base64 (URL-safe)
  const json = JSON.stringify(toSave);
  const b64 = btoa(unescape(encodeURIComponent(json)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
  return b64;
}

/** Export only scene state suitable for a public, restorable URL. */
export function exportSceneConfig(params) {
  const toSave = configSnapshot(params, SHAREABLE);
  const json = JSON.stringify(toSave);
  return btoa(unescape(encodeURIComponent(json)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

/** Import config from a base64 string. Returns null on parse error. */
export function importConfig(s) {
  try {
    // Add padding back
    let b64 = s.replace(/-/g, '+').replace(/_/g, '/');
    while (b64.length % 4) b64 += '=';
    const json = decodeURIComponent(escape(atob(b64)));
    return JSON.parse(json);
  } catch (e) {
    console.warn('Failed to import config:', e);
    return null;
  }
}

/** Build a shareable URL with the config embedded in the hash. */
export function buildShareUrl(params, baseUrl) {
  const code = exportSceneConfig(params);
  const u = new URL(baseUrl || window.location.href);
  // Version the scene schema so a future migration can coexist with links
  // already shared from this release.
  u.hash = 'scene=v1.' + code;
  return u.toString();
}

/** Read config from the URL hash. Returns null if absent or invalid. */
export function readUrlConfig() {
  if (typeof window === 'undefined') return null;
  const h = window.location.hash;
  if (!h) return null;
  if (h.startsWith('#scene=v1.')) return importConfig(h.slice('#scene=v1.'.length));
  // Backward compatibility with the original unversioned config links.
  if (h.startsWith('#config=')) return importConfig(h.slice('#config='.length));
  return null;
}

/** Auto-save: call once with current params, and again whenever they change. */
export function startAutoSave(getParams) {
  // Save on every param change (debounced inside saveConfig)
  if (typeof window === 'undefined') return;
  // Save on visibility change (mobile) and unload
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') saveConfig(getParams(), { immediate: true });
  });
  window.addEventListener('pagehide', () => saveConfig(getParams(), { immediate: true }));
  window.addEventListener('beforeunload', () => saveConfig(getParams(), { immediate: true }));
}

// Imported config can come from an UNTRUSTED source — the `#config=` share-link
// hash is attacker-controllable, and several params (shape, poly4d, dynkin, …)
// are interpolated into innerHTML by the HUD. All legitimate string values are
// simple identifiers/enums, so we reject any string containing characters that
// could carry markup. This is the chokepoint every load path funnels through
// (readUrlConfig, loadConfig, and the paste importer all call applyConfig).
const SAFE_STRING = /^[\w .:+/\-]{0,80}$/;
const OBJECT_KEYS = new Set(['cameraBookmarks', 'fxByView']);
const STRING_ARRAY_KEYS = new Set(['autoSliders']);
const FORBIDDEN_KEYS = new Set(['__proto__', 'constructor', 'prototype']);

function sanitizeNestedObject(obj, depth = 0) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj) || depth > 3) return undefined;
  const out = Object.create(null);
  let count = 0;
  for (const k of Object.keys(obj)) {
    if (FORBIDDEN_KEYS.has(k) || !SAFE_STRING.test(k)) continue;
    if (++count > 64) break;
    const val = obj[k];
    if (typeof val === 'string') {
      if (SAFE_STRING.test(val)) out[k] = val;
    } else if (typeof val === 'number') {
      if (Number.isFinite(val)) out[k] = val;
    } else if (typeof val === 'boolean') {
      out[k] = val;
    } else if (Array.isArray(val) && val.length <= 16 && val.every(n => typeof n === 'number' && Number.isFinite(n))) {
      out[k] = val.slice();
    } else if (val && typeof val === 'object' && !Array.isArray(val)) {
      const nested = sanitizeNestedObject(val, depth + 1);
      if (nested !== undefined) out[k] = nested;
    }
  }
  return Object.assign({}, out);
}

function sanitizeConfigValue(key, v) {
  if (OBJECT_KEYS.has(key)) {
    return sanitizeNestedObject(v, 0);
  }
  if (STRING_ARRAY_KEYS.has(key)) {
    if (!Array.isArray(v)) return undefined;
    return v.filter(item => typeof item === 'string' && SAFE_STRING.test(item)).slice(0, 32);
  }
  if (typeof v === 'string') return SAFE_STRING.test(v) ? v : undefined;
  if (typeof v === 'number') return Number.isFinite(v) ? v : undefined;
  if (typeof v === 'boolean') return v;
  return undefined;
}

/** Apply a saved config to a params object, preserving non-persistent fields. */
export function applyConfig(target, source) {
  if (!source || typeof source !== 'object' || Array.isArray(source)) return target;
  for (const k of Object.keys(source)) {
    if (FORBIDDEN_KEYS.has(k) || !PERSISTABLE.has(k)) continue;
    const clean = sanitizeConfigValue(k, source[k]);
    if (clean !== undefined) target[k] = clean;
  }
  // Older builds saved the ambient camera as an implicit on-by-default value.
  // Only an explicit choice in a newer config should restore that motion.
  if (source.showAmbient === true && source.ambientMotionExplicit !== true) target.showAmbient = false;
  return target;
}

/** Show a brief "saved" indicator (creates + removes a small DOM element). */
export function showSavedToast(msg) {
  let toast = document.getElementById('e8-saved-toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'e8-saved-toast';
    toast.className = 'saved-toast';
    document.body.appendChild(toast);
  }
  toast.textContent = msg || 'Saved';
  toast.classList.add('visible');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => toast.classList.remove('visible'), 1500);
}
