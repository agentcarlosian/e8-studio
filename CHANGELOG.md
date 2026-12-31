# Changelog

## Unreleased

- Made presentation fill the window, kept a persistent Exit full screen control, and restored the canvas after WebGL context loss without a full reload.
- Faced Dynkin, Tiling Lab, and Root Lab toward the camera, and placed Dynkin weight labels on their nodes.
- Showed Start Here on the phone-browser canvas, restored truncated HUD context, moved the phone scene readout below the quality chip so it no longer collides with the title, and kept planar teaching views readable on first open.
- Applied catalog effects to 4D polytope faces and Platonic vertex nodes, removed the duplicate Space starfield, and kept Quasicrystal on its clean renderer.
- Preserved a saved background mood when Low quality temporarily draws Void, and dimmed the densest environments so the figure stays readable.
- Dismissed the Start Here chooser after any first-run path, added an explicit close control, restored View/Visuals/Learn across reloads, and kept studio keyboard shortcuts available after using the panel.
- Moved the Tools menu off the view grid, made the footer caption follow the active view, and tightened command-palette and guided-tour keyboard semantics.
- Made ambient camera drift an explicit Motion choice. Static Coxeter scenes now stay still with FX Off; older saved defaults and scene links no longer silently re-enable drift, while deliberate choices persist. Manual Coxeter/Petrie drags now stop at pointer release instead of adding several seconds of hidden flick momentum.
- Kept accepted E8 quasicrystal points at stable screen coordinates as the window moves, fitted baseline departures in linked comparisons, and preserved mode-specific point sizes. Nearby diffraction changes reuse bounded structure-factor sums; dense Pattern links use an exact short-radius fast path.
- Loaded only default E8 data at web startup and fetched other view data on selection. Failed view loads now repair saved state. Web builds include the existing Canvas2D mobile Studio as the no-WebGL route; single-file desktop copies give accurate fallback guidance.
- Isolated Capacitor input under `dist/mobile`, added an asset-inventory gate, and made optional offline PWA caches follow built content with online-first navigation and a two-build update test.
- Aligned mobile lesson navigation with the shared prerequisite order, allowed each mobile experiment step to reopen, preserved desktop Learning Center search and disclosure state, moved focus into the guided coach, and qualified finite diffraction wording.
- Added first-visit routes for geometry, beginner learning, and curated visual work; active-view labels now name the relevant selection and qualify McKay-inspired highlighting.
- Added a linked E8 quasicrystal comparison that shows Pattern, Window, and finite-patch Diffraction together, with point-entry and peak-change summaries and a mobile-safe comparison panel.
- Split nondefault web renderers into on-demand modules, kept the E8 default ready at first render, and preserved direct factories in self-contained desktop artifacts. View loading and lifecycle ownership now have explicit modules and tests.
- Redesigned the Learning Center around a question-led home, clearer lesson hierarchy, worked-example-first reading, collapsible sources, and beginner-facing purpose statements across all 13 lessons; the shared mobile reader also shows the new purpose and example order.
- Fixed a stale hardcoded file-URL smoke test, redundant experiment view construction, comparison visibility behind the phone drawer, and resource-disclosure visibility.
- Added a ninth interactive view, the Coxeter Tiling Lab, which dualizes A₂, B₂, G₂, and H₂ root directions into periodic and quasiperiodic rhombus fields.
- Added multigrid, root-star, edge, tile, vertex, relief, density, and animated-flow controls across desktop and mobile, with full palette and effect support.
- Added portable JSON and OBJ tiling exports, a sourced lesson, two readings, a guided three-stage comparison, a quiz, contextual explanations, and deterministic geometry tests.
- Completed the model selector as a balanced 3×3 grid while keeping Root Lab, Tiling Lab, and Dynkin outside the automatic visual showcase.
- Restored circular model Spin as a control independent from camera Orbit, with separate speed controls and support for combining both motions.
- Reworked the desktop Learning Center with reliable two-pane scrolling, clearer curriculum progress, stronger lesson hierarchy, polished actions, and responsive small-screen behavior.
- Replaced the timed tooltip tour and redundant E8 navigation action with one clearly labeled, self-paced Learning Center, preserving the former tour readings inside relevant lessons.

## 0.2.0 — Studio overhaul

E8 Studio has grown from a focused E8 visualization into a cross-platform mathematical visualization studio while keeping the E8 root system at its center.

### Highlights

- Redesigned the desktop and mobile control systems around clear **View**, **Visuals**, and **Learn** workspaces, with persistent tabs and easier access to quality, motion, effects, and capture controls.
- Expanded the Studio to eight manually selectable views: Bloom, Platonic solids, E8 Coxeter, the 600-cell, regular 4D polytopes, E8 SDF, a generated rank-2 Root Lab, and E₆/E₇/E₈ Dynkin diagrams.
- Brought desktop and mobile features into closer alignment with broader model, palette, background, effect, camera, animation, and learning controls while retaining mobile performance safeguards.
- Improved rendering across E8 chords and roots, Platonic and 4D geometry, vertex nodes, backgrounds, effects, and the raymarched SDF view.
- Reworked selection and reset behavior so controls remain tied to the active model, incompatible settings stay out of the way, and panels reopen where the user left them.
- Expanded the educational experience with four learning paths, ten structured lessons, 30 guided Studio experiment steps, contextual explanations, mathematical references, quizzes, a glossary, a generated Root Lab, and a dedicated Dynkin reference view.
- Added persistent experiment progress, prerequisite guidance, cross-topic connections, and compact desktop/mobile coaching that keeps the visualization visible while learners investigate it.
- Strengthened standalone, web, desktop, and mobile build verification to keep the different distributions consistent.

Root Lab and Dynkin diagrams remain available for intentional mathematical exploration but are excluded from **Auto Model**, which stays focused on the Studio’s denser visual scenes.
