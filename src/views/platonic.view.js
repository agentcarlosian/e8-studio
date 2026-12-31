import { convexHullFaces } from '../math/convex-hull.js';
// platonic.view.js — Render a single Platonic solid in 3D
//
// Wireframe edges with translucent face fill.
// Drag-rotate comes from the global orbit camera; view adds optional
// per-shape slow auto-rotation.

import * as THREE from 'three';
import { colorAt } from '../ui/palettes.js';
import { FX_MODE_MAP } from '../fx/fx-shader.js';
import { getStellation, STELLATION_NAMES } from '../math/stellations.js';
import { deformPlatonicVert } from '../math/morph.js';
import { LineFXMaterial } from '../fx/fx-line-shader.js';
import { SurfaceFXMaterial, makeTriangleBarycentrics } from '../fx/fx-surface-material.js';

// Round 9: the four Kepler–Poinsot star polyhedra are not in data/platonic.json
// (their faces are self-intersecting, which doesn't fit the triangle-list
// format). Instead we derive verts/edges at runtime from the same φ-based
// coordinates as the icosahedron/dodecahedron. See math/stellations.js.
const STELLATION_SET = new Set(STELLATION_NAMES);

// Self-intersecting star faces contain coplanar overlapping triangles. If
// those transparent triangles write depth, tiny precision changes while the
// model rotates decide which overlap wins and the flat regions visibly flash.
// Convex solids still benefit from normal depth writes; stars must blend their
// overlaps without modifying the depth buffer.
export function shouldWritePlatonicFaceDepth(shapeName) {
  return !STELLATION_SET.has(shapeName);
}

// ── Convex-hull face triangulation ─────────────────────────────────────────
export function createPlatonicView({ data, palette, scale: baseScale, context = {} }) {
  const group = new THREE.Group();
  group.name = 'Platonic';
  const runtimeParams = () => context.params || (typeof window !== 'undefined' ? window.__app?.params : null) || {};

  // Resolve current shape via the shared runtime params.
  // Helper: build a single Platonic solid (or star stellation) at the given
  // world scale. Returns every FX-aware material for uniform updating.
  function buildSolid(shapeName, worldScale, colorT, spread = 0.7) {
    const blendMode = runtimeParams().blendMode || 'spectrum';
    const isStar = STELLATION_SET.has(shapeName);
    const materials = [];
    // Star polyhedra: pull derived geometry from the stellations module.
    // Fall back to data.platonic for the five convex solids.
    let shape, faces;
    if (STELLATION_SET.has(shapeName)) {
      const st = getStellation(shapeName);
      shape = st ? { verts: st.verts, edges: st.edges } : null;
      // Kepler–Poinsot stars have intentionally self-intersecting faces that are
      // NOT the convex hull, so we must use their explicit face list.
      faces = st ? (st.faces || []) : [];
    } else {
      shape = data.platonic[shapeName];
      // Convex solids: compute a correct triangulation from the hull. The faces
      // in data/platonic.json are wrong (they slice through the solid), so we
      // ignore them entirely here.
      faces = shape ? convexHullFaces(shape.verts) : [];
    }
    if (!shape) return null;
    const verts = shape.verts;
    const edges = shape.edges;
    // Captured for in-place morph deformation (see refillSolid / deformVert).
    let faceGeo = null, lineGeo = null, lineMaterial = null;

    const positions = new Float32Array(verts.length * 3);
    for (let i = 0; i < verts.length; i++) {
      positions[i*3]     = verts[i][0] * worldScale;
      positions[i*3 + 1] = verts[i][1] * worldScale;
      positions[i*3 + 2] = verts[i][2] * worldScale;
    }

    // Per-vertex palette colours, spread around the solid's base colorT by
    // azimuth (angle about Y). Without this the whole solid was one flat colour,
    // so a multi-colour palette (e.g. neon) collapsed to a single hue. `spread`
    // controls how wide a band of the palette wraps the solid (small for stacked
    // modes so the nested solids stay distinguishable).
    const vertColor = verts.map((v) => {
      const az = (Math.atan2(v[2], v[0]) + Math.PI) / (2 * Math.PI); // 0..1
      const tt = Math.max(0, Math.min(1, colorT + (az - 0.5) * spread));
      return new THREE.Color(colorAt(palette, tt, blendMode));
    });

    // Solid faces — translucent fill so the polyhedron reads as 3D, not
    // just a wireframe. Without this the shape looks like dots + lines.
    if (faces.length > 0) {
      const faceVerts = new Float32Array(faces.length * 9);
      const faceCols = new Float32Array(faces.length * 9);
      for (let f = 0; f < faces.length; f++) {
        const [a, b, c] = faces[f];
        faceVerts[f*9]     = positions[a*3];
        faceVerts[f*9 + 1] = positions[a*3 + 1];
        faceVerts[f*9 + 2] = positions[a*3 + 2];
        faceVerts[f*9 + 3] = positions[b*3];
        faceVerts[f*9 + 4] = positions[b*3 + 1];
        faceVerts[f*9 + 5] = positions[b*3 + 2];
        faceVerts[f*9 + 6] = positions[c*3];
        faceVerts[f*9 + 7] = positions[c*3 + 1];
        faceVerts[f*9 + 8] = positions[c*3 + 2];
        const ca = vertColor[a], cb = vertColor[b], cc = vertColor[c];
        faceCols[f*9]   = ca.r; faceCols[f*9+1] = ca.g; faceCols[f*9+2] = ca.b;
        faceCols[f*9+3] = cb.r; faceCols[f*9+4] = cb.g; faceCols[f*9+5] = cb.b;
        faceCols[f*9+6] = cc.r; faceCols[f*9+7] = cc.g; faceCols[f*9+8] = cc.b;
      }
      faceGeo = new THREE.BufferGeometry();
      faceGeo.setAttribute('position', new THREE.Float32BufferAttribute(faceVerts, 3));
      faceGeo.setAttribute('color', new THREE.Float32BufferAttribute(faceCols, 3));
      faceGeo.setAttribute('fxBarycentric', new THREE.Float32BufferAttribute(makeTriangleBarycentrics(faces.length), 3));
      faceGeo.computeVertexNormals();
      const faceMat = new SurfaceFXMaterial({
        star: isStar,
        vertexColors: true,                     // per-vertex palette spread
        emissive: new THREE.Color(colorAt(palette, colorT + 0.1, blendMode)),
        emissiveIntensity: isStar ? 0.44 : 0.3,
        metalness: isStar ? 0.05 : 0.12,
        roughness: isStar ? 0.36 : 0.48,
        transparent: true,
        opacity: isStar ? 0.34 : 0.58,
        side: THREE.DoubleSide,
        depthWrite: shouldWritePlatonicFaceDepth(shapeName),
        depthTest: true,
        blending: THREE.NormalBlending,
      });
      const faceMesh = new THREE.Mesh(faceGeo, faceMat);
      faceMesh.name = isStar ? 'star-polyhedron-faces' : 'platonic-faces';
      faceMesh.renderOrder = isStar ? 1 : 0;
      group.add(faceMesh);
      materials.push(faceMat);
    }

    // Edges as line segments (slightly fainter)
    if (edges.length > 0) {
      const linePositions = [];
      for (const [a, b] of edges) {
        linePositions.push(
          positions[a*3], positions[a*3+1], positions[a*3+2],
          positions[b*3], positions[b*3+1], positions[b*3+2],
        );
      }
      lineGeo = new THREE.BufferGeometry();
      lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(linePositions, 3));
      lineMaterial = new LineFXMaterial({
        color: new THREE.Color(colorAt(palette, Math.min(1, colorT + 0.18), blendMode)),
        transparent: true,
        opacity: isStar ? 0.98 : 0.84,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      const edgeObject = new THREE.LineSegments(lineGeo, lineMaterial);
      edgeObject.name = isStar ? 'star-polyhedron-edges' : 'platonic-edges';
      edgeObject.renderOrder = 2;
      group.add(edgeObject);
      materials.push(lineMaterial);
    }

    // Optional clean vertex markers. They are deliberately off by default so
    // the solids keep the sphere-free silhouette requested for both desktop
    // and mobile; the View toggle makes them available when useful.
    const pointGeo = new THREE.BufferGeometry();
    pointGeo.setAttribute('position', new THREE.BufferAttribute(positions.slice(), 3));
    const pointColor = new THREE.Color(colorAt(palette, Math.min(1, colorT + 0.25), blendMode));
    const pointMaterial = new THREE.ShaderMaterial({
      uniforms: {
        uPixelRatio: { value: typeof window !== 'undefined' ? (window.devicePixelRatio || 1) : 1 },
        uBaseSize: { value: 0.075 * worldScale },
        uOpacity: { value: 0.95 },
        uTime: { value: 0 },
        uFXMode: { value: 0 },
        uFXIntensity: { value: 0.5 },
        uColor: { value: pointColor },
      },
      vertexShader: `
        uniform float uPixelRatio;
        uniform float uBaseSize;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = uBaseSize * uPixelRatio * (300.0 / max(0.001, -mv.z));
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor;
        uniform float uOpacity;
        uniform int uFXMode;
        uniform float uFXIntensity;
        uniform float uTime;
        void main() {
          vec2 c = gl_PointCoord - vec2(0.5);
          float d = length(c);
          if (d > 0.5) discard;
          float a = smoothstep(0.5, 0.08, d);
          vec3 col = uColor;
          if (uFXMode == 1) col += uColor * smoothstep(0.5, 0.05, d) * uFXIntensity * 1.8;
          if (uFXMode == 21) col = mix(col, vec3(0.35, 0.95, 1.0), 0.45 * uFXIntensity);
          gl_FragColor = vec4(col, a * uOpacity);
        }
      `,
      transparent: true,
      depthWrite: false,
    });
    const pointObject = new THREE.Points(pointGeo, pointMaterial);
    pointObject.name = 'platonic-vertex-nodes';
    pointObject.visible = !!runtimeParams().showVertices;
    group.add(pointObject);
    materials.push(pointMaterial);

    // Record everything the morph deformer needs to rewrite the buffers in place
    // (no object churn → no fxRuntime leak, smooth live morphing + auto-animate).
    group.userData.solids.push({ verts, worldScale, faces, edges, faceGeo, lineGeo, pointGeo, pointMaterial, pointObject });
    return materials;
  }

  // Rewrite one solid's face and edge buffers from its base verts + morph.
  // The deformation lives in math/morph.js so the SVG/OBJ export deforms identically.
  function refillSolid(rec, m) {
    const { verts, worldScale, faces, edges, faceGeo, lineGeo, pointGeo } = rec;
    const n = verts.length;
    const pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const d = deformPlatonicVert(verts[i][0], verts[i][1], verts[i][2], m);
      pos[i*3] = d[0] * worldScale; pos[i*3+1] = d[1] * worldScale; pos[i*3+2] = d[2] * worldScale;
    }
    if (faceGeo) {
      const fa = faceGeo.attributes.position.array;
      for (let f = 0; f < faces.length; f++) {
        const [a, b, c] = faces[f];
        fa[f*9]=pos[a*3];   fa[f*9+1]=pos[a*3+1]; fa[f*9+2]=pos[a*3+2];
        fa[f*9+3]=pos[b*3]; fa[f*9+4]=pos[b*3+1]; fa[f*9+5]=pos[b*3+2];
        fa[f*9+6]=pos[c*3]; fa[f*9+7]=pos[c*3+1]; fa[f*9+8]=pos[c*3+2];
      }
      faceGeo.attributes.position.needsUpdate = true;
      faceGeo.computeVertexNormals();
    }
    if (lineGeo) {
      const la = lineGeo.attributes.position.array;
      let k = 0;
      for (const [a, b] of edges) {
        la[k++]=pos[a*3]; la[k++]=pos[a*3+1]; la[k++]=pos[a*3+2];
        la[k++]=pos[b*3]; la[k++]=pos[b*3+1]; la[k++]=pos[b*3+2];
      }
      lineGeo.attributes.position.needsUpdate = true;
    }
    if (pointGeo) {
      pointGeo.attributes.position.array.set(pos);
      pointGeo.attributes.position.needsUpdate = true;
    }
  }

  // Apply the current morph to every built solid. Returns the morph signature so
  // the caller can skip work when nothing changed.
  function applyMorph(m) {
    const solids = group.userData.solids || [];
    for (const rec of solids) refillSolid(rec, m);
  }

  // Build only the selected solid. The former dual/all/nested stack modes made
  // the model difficult to read and have been removed from the product UI.
  const buildForShape = (shapeName) => {
    for (const material of group.userData.materials || []) {
      context.unregisterFXMaterial?.(material);
    }
    while (group.children.length) {
      const c = group.children.pop();
      if (c.geometry) c.geometry.dispose();
      if (c.material) c.material.dispose();
    }
    group.userData.materials = [];
    group.userData.solids = [];

    const R = baseScale;
    const materials = buildSolid(shapeName, R, 0.5, 0.95);
    if (materials) {
      group.userData.materials.push(...materials);
      for (const material of materials) context.registerFXMaterial?.(material);
    }
  };
  const R = baseScale;
  // Bounding sphere outline (faint)
  const sphereGeo = new THREE.SphereGeometry(R * 1.05, 32, 16);
  const sphereMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(colorAt(palette, 0.3)),
    wireframe: true,
    transparent: true,
    opacity: 0.06,
  });
  group.add(new THREE.Mesh(sphereGeo, sphereMat));

  // Initial build
  const initialShape = runtimeParams().shape || 'icosahedron';
  buildForShape(initialShape);

  let lastShape = initialShape;
  let builtTime = 0;
  let lastMorphSig = null;

  return {
    group,
    object3d: group,
    name: 'platonic',

    update(dt, time, params) {
      // Shared Extrude control: stretch the solid through depth while slightly
      // tightening its face plane, producing a clear push/pull deformation.
      const extrude = Math.max(0, Math.min(1, params.e8MorphT ?? 0));
      group.scale.set(1 - extrude * 0.08, 1 - extrude * 0.08, 1 + extrude * 0.75);
      // Rebuild on shape change
      const cur = runtimeParams().shape;
      let rebuilt = false;
      if (cur && cur !== lastShape) {
        lastShape = cur;
        buildForShape(cur);
        builtTime = time;
        rebuilt = true;
      }
      // Parametric morph (twist / spike / jitter) — deform the solid in place
      // when a morph slider moves (or after a rebuild). Cheap: the solids are
      // ≤20 verts, and we only refill when the signature changes.
      const morph = {
        twist: params.shapeTwist || 0,
        spike: params.shapeSpike || 0,
        jitter: params.shapeJitter || 0,
      };
      const sig = `${morph.twist}|${morph.spike}|${morph.jitter}`;
      if (rebuilt || sig !== lastMorphSig) {
        applyMorph(morph);
        lastMorphSig = sig;
      }
      // Optional model rotation, independent from camera orbit.
      // Slowed during video recording so edges stay sharp under compression.
      if (params.autoRotate) {
        const recScale = params._recording ? (params._recordingMotionScale ?? 0.4) : 1;
        const rs = params.rotationSpeed * recScale;
        group.rotation.y += dt * rs;
        group.rotation.x += dt * rs * 0.4;
      }
      // FX uniform updates. Use the canonical name→id map from
      // fx-shader.js so every FX mode (0–23) is reachable — the old local map
      // only covered 0–5, silently disabling modes 6–23 in this view.
      if (group.userData.materials) {
        for (const m of group.userData.materials) {
          if (m.uniforms) {
            if (m.uniforms.uFXMode) m.uniforms.uFXMode.value = FX_MODE_MAP[params.fxMode] ?? 0;
            if (m.uniforms.uFXIntensity) m.uniforms.uFXIntensity.value = params.fxIntensity ?? 0.5;
            if (m.uniforms.uTime) m.uniforms.uTime.value = time;
          }
        }
      }
      for (const solid of group.userData.solids || []) {
        solid.pointObject.visible = !!params.showVertices;
        if (solid.pointMaterial.uniforms?.uBaseSize) {
          solid.pointMaterial.uniforms.uBaseSize.value = 0.075 * solid.worldScale * (params.pointScale || 1);
        } else {
          solid.pointMaterial.size = 0.075 * solid.worldScale * (params.pointScale || 1);
        }
      }
      for (const child of group.children) {
        if (child.name === 'platonic-faces' || child.name === 'star-polyhedron-faces') child.visible = params.showFaces !== false;
      }
    },

    dispose() {
      group.traverse(obj => {
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) obj.material.dispose();
      });
    },
  };
}
