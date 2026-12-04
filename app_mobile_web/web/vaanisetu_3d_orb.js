/**
 * VaaniSetu Self-Hosted 3D WebGL Acoustic Orb (Local vendor/three.min.js + 2D Fallback)
 * Runs outside Flutter frames & AudioWorklets; caps DPR <= 2, auto-pauses on document.hidden,
 * recovers on webglcontextlost/restored, and honors prefers-reduced-motion.
 */
(function () {
  "use strict";

  const LOCAL_THREE_URL = "vendor/three.min.js";
  const containers = new Map();
  let threePromise = null;

  function loadThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (threePromise) return threePromise;
    threePromise = new Promise((resolve) => {
      try {
        const s = document.createElement("script");
        s.src = LOCAL_THREE_URL;
        s.async = true;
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
        return { primary: "#FF6B1A", secondary: "#F59E0B", glow: "rgba(255,107,26,0.48)" };
      case "translating":
        return { primary: "#6366F1", secondary: "#38BDF8", glow: "rgba(99,102,241,0.46)" };
      case "speaking":
        return { primary: "#10B981", secondary: "#14B8A6", glow: "rgba(16,185,129,0.50)" };
      case "offline":
        return { primary: "#0EA5E9", secondary: "#64748B", glow: "rgba(14,165,233,0.36)" };
      default:
        return { primary: "#F26419", secondary: "#1E3A8A", glow: "rgba(242,100,25,0.36)" };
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
      amplitude: 0.12,
      targetAmplitude: 0.12,
      destroyed: false,
      rafId: 0,
      renderer: null,
      scene: null,
      camera: null,
      sphere: null,
      ring: null,
      particles: null,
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
        const w = Math.max(host.clientWidth || 180, 72);
        const h = Math.max(host.clientHeight || 180, 72);
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
        }
        ctx.save();
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, w, h);

        ctrl.amplitude += (ctrl.targetAmplitude - ctrl.amplitude) * 0.2;
        if (!reducedMotion && !document.hidden) {
          ctrl.phase += 0.028 + ctrl.amplitude * 0.08;
        }
        const cx = w / 2;
        const cy = h / 2;
        const baseR = Math.min(w, h) * 0.30;
        const pulseR = baseR * (1 + ctrl.amplitude * 0.22);
        const palette = stateColors(ctrl.state);

        const grad = ctx.createRadialGradient(cx, cy, pulseR * 0.2, cx, cy, pulseR * 1.5);
        grad.addColorStop(0, palette.glow);
        grad.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(cx, cy, pulseR * 1.5, 0, Math.PI * 2);
        ctx.fill();

        for (let i = 0; i < 22; i++) {
          const angle = ctrl.phase + (i * Math.PI * 2) / 22;
          const wobble = Math.sin(ctrl.phase * 2.2 + i) * (3 + ctrl.amplitude * 8);
          const rx = cx + Math.cos(angle) * (pulseR * 1.2 + wobble);
          const ry = cy + Math.sin(angle) * (pulseR * 1.2 + wobble);
          ctx.fillStyle = i % 2 === 0 ? palette.primary : palette.secondary;
          ctx.globalAlpha = 0.85;
          ctx.beginPath();
          ctx.arc(rx, ry, i % 3 === 0 ? 3.2 : 2.0, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;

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
          canvas.addEventListener("webglcontextlost", (e) => {
            e.preventDefault();
            if (ctrl.rafId) cancelAnimationFrame(ctrl.rafId);
            ctrl.rafId = 0;
          });
          canvas.addEventListener("webglcontextrestored", () => {
            if (!ctrl.destroyed && typeof ctrl.redraw === "function") ctrl.redraw();
          });

          const renderer = new THREE.WebGLRenderer({
            canvas,
            alpha: true,
            antialias: true,
            powerPreference: "high-performance",
          });
          renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
          const w = Math.max(host.clientWidth || 200, 80);
          const h = Math.max(host.clientHeight || 200, 80);
          renderer.setSize(w, h, false);

          const scene = new THREE.Scene();
          const camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 50);
          camera.position.z = 3.85;

          const geo = new THREE.IcosahedronGeometry(0.95, 3);
          const basePositions = Float32Array.from(geo.attributes.position.array);
          const mat = new THREE.MeshStandardMaterial({
            color: stateColors(ctrl.state).primary,
            emissive: stateColors(ctrl.state).secondary,
            emissiveIntensity: 0.42,
            roughness: 0.22,
            metalness: 0.52,
          });
          const sphere = new THREE.Mesh(geo, mat);
          scene.add(sphere);

          const wire = new THREE.Mesh(
            new THREE.IcosahedronGeometry(1.06, 2),
            new THREE.MeshBasicMaterial({
              color: 0xffffff,
              wireframe: true,
              transparent: true,
              opacity: 0.16,
            })
          );
          sphere.add(wire);

          const ringGeo = new THREE.TorusGeometry(1.42, 0.032, 12, 64);
          const ringMat = new THREE.MeshBasicMaterial({
            color: stateColors(ctrl.state).secondary,
            transparent: true,
            opacity: 0.78,
          });
          const ring = new THREE.Mesh(ringGeo, ringMat);
          ring.rotation.x = Math.PI * 0.34;
          scene.add(ring);

          // 22-Language Orbital Particle Ring
          const particlePositions = new Float32Array(22 * 3);
          for (let i = 0; i < 22; i++) {
            const theta = (i * Math.PI * 2) / 22;
            particlePositions[i * 3] = Math.cos(theta) * 1.62;
            particlePositions[i * 3 + 1] = Math.sin(theta) * 1.62 * 0.52;
            particlePositions[i * 3 + 2] = Math.sin(theta) * 0.85;
          }
          const pGeo = new THREE.BufferGeometry();
          pGeo.setAttribute("position", new THREE.BufferAttribute(particlePositions, 3));
          const particles = new THREE.Points(
            pGeo,
            new THREE.PointsMaterial({ color: 0xfbbf24, size: 0.09, transparent: true, opacity: 0.9 })
          );
          scene.add(particles);

          const light1 = new THREE.DirectionalLight(0xffffff, 1.5);
          light1.position.set(2.5, 3, 4);
          scene.add(light1);
          const light2 = new THREE.PointLight(0xff7a33, 1.1, 10);
          light2.position.set(-2, -1.5, 2.5);
          scene.add(light2);
          scene.add(new THREE.AmbientLight(0xffffff, 0.55));

          ctrl.renderer = renderer;
          ctrl.scene = scene;
          ctrl.camera = camera;
          ctrl.sphere = sphere;
          ctrl.ring = ring;
          ctrl.particles = particles;

          function animate() {
            if (ctrl.destroyed) return;
            if (document.hidden || ctrl.mode === "lite") {
              ctrl.rafId = 0;
              return;
            }
            ctrl.amplitude += (ctrl.targetAmplitude - ctrl.amplitude) * 0.18;
            ctrl.phase += 0.03 + ctrl.amplitude * 0.06;
            const palette = stateColors(ctrl.state);
            sphere.material.color.set(palette.primary);
            sphere.material.emissive.set(palette.secondary);
            ring.material.color.set(palette.secondary);

            // Vertex acoustic displacement
            const posAttr = geo.attributes.position;
            const ampScale = 0.04 + ctrl.amplitude * 0.18;
            for (let i = 0; i < posAttr.count; i++) {
              const bx = basePositions[i * 3];
              const by = basePositions[i * 3 + 1];
              const bz = basePositions[i * 3 + 2];
              const wave = Math.sin(bx * 3.1 + ctrl.phase) * Math.cos(by * 3.1 - ctrl.phase);
              const s = 1 + wave * ampScale;
              posAttr.setXYZ(i, bx * s, by * s, bz * s);
            }
            posAttr.needsUpdate = true;

            const scaleOrb = 1 + ctrl.amplitude * 0.18;
            sphere.scale.set(scaleOrb, scaleOrb, scaleOrb);
            sphere.rotation.y += 0.011 + ctrl.amplitude * 0.03;
            sphere.rotation.x += 0.005;
            ring.rotation.z -= 0.015 + ctrl.amplitude * 0.025;
            particles.rotation.y += 0.014 + ctrl.amplitude * 0.02;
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
      const host = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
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
      ctrl.targetAmplitude = Number.isFinite(val) ? Math.max(0.06, Math.min(1.0, val)) : 0.12;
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
