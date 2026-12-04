/**
 * VaaniSetu Lazy 3D WebGL Acoustic Orb (Three.js + Graceful 2D Canvas Fallback)
 * Runs outside the Flutter frame pipeline & audio capture path; caps DPR <= 2,
 * pauses when document.hidden, and honors prefers-reduced-motion.
 */
(function () {
  "use strict";

  const THREE_CDN = "https://cdn.jsdelivr.net/npm/three@0.159.0/build/three.min.js";
  const containers = new Map();
  let threePromise = null;

  function loadThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (threePromise) return threePromise;
    threePromise = new Promise((resolve) => {
      try {
        if (navigator && navigator.onLine === false) {
          resolve(null);
          return;
        }
        const s = document.createElement("script");
        s.src = THREE_CDN;
        s.async = true;
        s.crossOrigin = "anonymous";
        s.onload = () => resolve(window.THREE || null);
        s.onerror = () => resolve(null);
        document.head.appendChild(s);
      } catch (_) {
        resolve(null);
      }
    });
    return threePromise;
  }

  function stateColors(state) {
    switch (state) {
      case "listening":
        return { primary: "#FF6B1A", secondary: "#F59E0B", glow: "rgba(255,107,26,0.45)" };
      case "translating":
        return { primary: "#7C3AED", secondary: "#38BDF8", glow: "rgba(124,58,237,0.45)" };
      case "speaking":
        return { primary: "#10B981", secondary: "#14B8A6", glow: "rgba(16,185,129,0.48)" };
      case "offline":
        return { primary: "#0EA5E9", secondary: "#64748B", glow: "rgba(14,165,233,0.35)" };
      default:
        return { primary: "#F97316", secondary: "#1E3A8A", glow: "rgba(249,115,22,0.32)" };
    }
  }

  function createController(host, options) {
    const canvas = document.createElement("canvas");
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.display = "block";
    canvas.style.pointerEvents = "none";
    host.innerHTML = "";
    host.appendChild(canvas);

    const ctrl = {
      host,
      canvas,
      state: (options && options.state) || "idle",
      mode: (options && options.mode) || "on",
      amplitude: 0.08,
      targetAmplitude: 0.08,
      destroyed: false,
      rafId: 0,
      renderer: null,
      scene: null,
      camera: null,
      sphere: null,
      ring: null,
      phase: 0,
    };

    const reducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function init2D() {
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      function draw2D() {
        if (ctrl.destroyed) return;
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const w = Math.max(host.clientWidth || 120, 64);
        const h = Math.max(host.clientHeight || 120, 64);
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
        }
        ctx.save();
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, w, h);

        ctrl.amplitude += (ctrl.targetAmplitude - ctrl.amplitude) * 0.18;
        if (!reducedMotion && !document.hidden) {
          ctrl.phase += 0.03 + ctrl.amplitude * 0.08;
        }
        const cx = w / 2;
        const cy = h / 2;
        const baseR = Math.min(w, h) * 0.34;
        const pulseR = baseR * (1 + ctrl.amplitude * 0.24);
        const palette = stateColors(ctrl.state);

        // Outer subtle acoustic halo
        const grad = ctx.createRadialGradient(cx, cy, pulseR * 0.25, cx, cy, pulseR * 1.45);
        grad.addColorStop(0, palette.glow);
        grad.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(cx, cy, pulseR * 1.45, 0, Math.PI * 2);
        ctx.fill();

        // 22-node Indic Constellation Ring
        for (let i = 0; i < 22; i++) {
          const angle = ctrl.phase + (i * Math.PI * 2) / 22;
          const wobble = Math.sin(ctrl.phase * 2 + i) * (ctrl.amplitude * 6);
          const rx = cx + Math.cos(angle) * (pulseR * 1.16 + wobble);
          const ry = cy + Math.sin(angle) * (pulseR * 1.16 + wobble);
          ctx.fillStyle = i % 2 === 0 ? palette.primary : palette.secondary;
          ctx.globalAlpha = 0.78;
          ctx.beginPath();
          ctx.arc(rx, ry, i % 3 === 0 ? 2.4 : 1.5, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;

        // Inner core sphere gradient
        const coreGrad = ctx.createLinearGradient(
          cx - pulseR,
          cy - pulseR,
          cx + pulseR,
          cy + pulseR
        );
        coreGrad.addColorStop(0, palette.primary);
        coreGrad.addColorStop(1, palette.secondary);
        ctx.fillStyle = coreGrad;
        ctx.beginPath();
        ctx.arc(cx, cy, pulseR, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();

        if (!document.hidden && !reducedMotion && ctrl.mode !== "lite") {
          ctrl.rafId = requestAnimationFrame(draw2D);
        } else {
          ctrl.rafId = 0;
        }
      }

      ctrl.redraw = draw2D;
      draw2D();
    }

    function initThreeOrFallback() {
      if (ctrl.mode === "lite" || reducedMotion) {
        init2D();
        return;
      }
      loadThree().then((THREE) => {
        if (ctrl.destroyed) return;
        if (!THREE) {
          init2D();
          return;
        }
        try {
          const renderer = new THREE.WebGLRenderer({
            canvas,
            alpha: true,
            antialias: true,
            powerPreference: "high-performance",
          });
          renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
          const w = Math.max(host.clientWidth || 120, 64);
          const h = Math.max(host.clientHeight || 120, 64);
          renderer.setSize(w, h, false);

          const scene = new THREE.Scene();
          const camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 50);
          camera.position.z = 3.6;

          const geo = new THREE.IcosahedronGeometry(1.0, 2);
          const mat = new THREE.MeshStandardMaterial({
            color: stateColors(ctrl.state).primary,
            emissive: stateColors(ctrl.state).secondary,
            emissiveIntensity: 0.35,
            roughness: 0.25,
            metalness: 0.45,
            wireframe: false,
          });
          const sphere = new THREE.Mesh(geo, mat);
          scene.add(sphere);

          const ringGeo = new THREE.TorusGeometry(1.42, 0.035, 10, 44);
          const ringMat = new THREE.MeshBasicMaterial({
            color: stateColors(ctrl.state).secondary,
            transparent: true,
            opacity: 0.72,
          });
          const ring = new THREE.Mesh(ringGeo, ringMat);
          ring.rotation.x = Math.PI * 0.32;
          scene.add(ring);

          const light1 = new THREE.DirectionalLight(0xffffff, 1.35);
          light1.position.set(2, 3, 4);
          scene.add(light1);
          scene.add(new THREE.AmbientLight(0xffffff, 0.55));

          ctrl.renderer = renderer;
          ctrl.scene = scene;
          ctrl.camera = camera;
          ctrl.sphere = sphere;
          ctrl.ring = ring;

          function animate() {
            if (ctrl.destroyed) return;
            if (document.hidden || ctrl.mode === "lite") {
              ctrl.rafId = 0;
              return;
            }
            ctrl.amplitude += (ctrl.targetAmplitude - ctrl.amplitude) * 0.18;
            const palette = stateColors(ctrl.state);
            sphere.material.color.set(palette.primary);
            sphere.material.emissive.set(palette.secondary);
            ring.material.color.set(palette.secondary);

            const s = 1 + ctrl.amplitude * 0.28;
            sphere.scale.set(s, s, s);
            sphere.rotation.y += 0.012 + ctrl.amplitude * 0.035;
            sphere.rotation.x += 0.006;
            ring.rotation.z -= 0.016 + ctrl.amplitude * 0.025;
            renderer.render(scene, camera);
            ctrl.rafId = requestAnimationFrame(animate);
          }

          ctrl.redraw = () => {
            if (!ctrl.rafId) animate();
          };
          animate();
        } catch (_) {
          init2D();
        }
      });
    }

    initThreeOrFallback();
    return ctrl;
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      containers.forEach((ctrl) => {
        if (ctrl && typeof ctrl.redraw === "function" && !ctrl.rafId && ctrl.mode !== "lite") {
          ctrl.redraw();
        }
      });
    }
  });

  window.VaaniSetu3DOrb = {
    mount(elOrId, options) {
      const host =
        typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
      if (!host) return false;
      const id = host.id || "orb-" + Date.now();
      this.unmount(id);
      const ctrl = createController(host, options || {});
      containers.set(id, ctrl);
      return true;
    },
    setState(id, state) {
      const ctrl = containers.get(id);
      if (!ctrl) return;
      ctrl.state = state || "idle";
      if (typeof ctrl.redraw === "function" && !ctrl.rafId) ctrl.redraw();
    },
    setAmplitude(id, rms) {
      const ctrl = containers.get(id);
      if (!ctrl) return;
      const val = Number(rms);
      ctrl.targetAmplitude = Number.isFinite(val) ? Math.max(0.04, Math.min(1.0, val)) : 0.08;
    },
    setMode(id, mode) {
      const ctrl = containers.get(id);
      if (!ctrl) return;
      ctrl.mode = mode === "lite" ? "lite" : "on";
      if (typeof ctrl.redraw === "function") ctrl.redraw();
    },
    unmount(id) {
      const ctrl = containers.get(id);
      if (!ctrl) return;
      ctrl.destroyed = true;
      if (ctrl.rafId) cancelAnimationFrame(ctrl.rafId);
      if (ctrl.renderer && typeof ctrl.renderer.dispose === "function") {
        ctrl.renderer.dispose();
      }
      containers.delete(id);
    },
  };
})();
