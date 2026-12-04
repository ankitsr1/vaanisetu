/**
 * VaaniSetu 3D Acoustic Orb Engine (Three.js GLSL Plasma Sphere + 2D Fallback)
 * Strict self-hosted asset (loaded lazily from vendor/three.min.js; zero third-party CDNs).
 * Exposes window.VaaniSetu3DOrb matching Dart @JS('VaaniSetu3DOrb') interop contract.
 */
(function () {
  "use strict";

  var instances = new Map();
  var pendingOpts = new Map();
  var threePromise = null;
  var LOCAL_THREE_URL = "vendor/three.min.js";

  var VERTEX_SHADER = [
    "uniform float uTime;",
    "uniform float uAmp;",
    "uniform float uSpeaking;",
    "varying vec3 vNormal;",
    "varying vec3 vWorldPos;",
    "varying float vDisp;",
    "vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }",
    "vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }",
    "vec4 permute(vec4 x) { return mod289(((x * 34.0) + 1.0) * x); }",
    "vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }",
    "float snoise(vec3 v) {",
    "  const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);",
    "  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);",
    "  vec3 i = floor(v + dot(v, C.yyy));",
    "  vec3 x0 = v - i + dot(i, C.xxx);",
    "  vec3 g = step(x0.yzx, x0.xyz);",
    "  vec3 l = 1.0 - g;",
    "  vec3 i1 = min(g.xyz, l.zxy);",
    "  vec3 i2 = max(g.xyz, l.zxy);",
    "  vec3 x1 = x0 - i1 + C.xxx;",
    "  vec3 x2 = x0 - i2 + C.yyy;",
    "  vec3 x3 = x0 - D.yyy;",
    "  i = mod289(i);",
    "  vec4 p = permute(permute(permute(",
    "    i.z + vec4(0.0, i1.z, i2.z, 1.0))",
    "    + i.y + vec4(0.0, i1.y, i2.y, 1.0))",
    "    + i.x + vec4(0.0, i1.x, i2.x, 1.0));",
    "  float n_ = 0.142857142857;",
    "  vec3 ns = n_ * D.wyz - D.xzx;",
    "  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);",
    "  vec4 x_ = floor(j * ns.z);",
    "  vec4 y_ = floor(j - 7.0 * x_);",
    "  vec4 x = x_ * ns.x + ns.yyyy;",
    "  vec4 y = y_ * ns.x + ns.yyyy;",
    "  vec4 h = 1.0 - abs(x) - abs(y);",
    "  vec4 b0 = vec4(x.xy, y.xy);",
    "  vec4 b1 = vec4(x.zw, y.zw);",
    "  vec4 s0 = floor(b0) * 2.0 + 1.0;",
    "  vec4 s1 = floor(b1) * 2.0 + 1.0;",
    "  vec4 sh = -step(h, vec4(0.0));",
    "  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;",
    "  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;",
    "  vec3 p0 = vec3(a0.xy, h.x);",
    "  vec3 p1 = vec3(a0.zw, h.y);",
    "  vec3 p2 = vec3(a1.xy, h.z);",
    "  vec3 p3 = vec3(a1.zw, h.w);",
    "  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));",
    "  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;",
    "  vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);",
    "  m = m * m;",
    "  return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));",
    "}",
    "void main() {",
    "  float t = uTime * mix(0.65, 1.35, clamp(uAmp + uSpeaking * 0.4, 0.0, 1.0));",
    "  float n1 = snoise(position * 1.45 + vec3(t * 0.42, t * 0.31, -t * 0.25));",
    "  float n2 = 0.5 * snoise(position * 2.65 - vec3(t * 0.55, -t * 0.28, t * 0.44));",
    "  float disp = (n1 + n2) * (0.045 + clamp(uAmp, 0.0, 1.0) * 0.13);",
    "  vec3 displaced = position + normal * disp;",
    "  vDisp = disp;",
    "  vNormal = normalize(normalMatrix * normal);",
    "  vec4 worldPos = modelViewMatrix * vec4(displaced, 1.0);",
    "  vWorldPos = worldPos.xyz;",
    "  gl_Position = projectionMatrix * worldPos;",
    "}"
  ].join("\n");

  var FRAGMENT_SHADER = [
    "uniform float uTime;",
    "uniform float uAmp;",
    "uniform float uListening;",
    "uniform float uSpeaking;",
    "varying vec3 vNormal;",
    "varying vec3 vWorldPos;",
    "varying float vDisp;",
    "void main() {",
    "  vec3 viewDir = normalize(-vWorldPos);",
    "  float fresnel = pow(1.0 - max(dot(normalize(vNormal), viewDir), 0.0), 2.35);",
    "  float wave = clamp(vDisp * 5.0 + 0.5, 0.0, 1.0);",
    "  vec3 deepIndigo = vec3(0.08, 0.14, 0.38);",
    "  vec3 royalBlue = vec3(0.24, 0.39, 0.94);",
    "  vec3 saffron = vec3(0.96, 0.46, 0.14);",
    "  vec3 amberSilk = vec3(1.00, 0.72, 0.40);",
    "  vec3 emerald = vec3(0.07, 0.68, 0.49);",
    "  vec3 base = mix(deepIndigo, royalBlue, smoothstep(0.15, 0.85, wave));",
    "  vec3 accent = mix(saffron, emerald, uSpeaking);",
    "  vec3 plasma = mix(base, accent, smoothstep(0.45, 0.98, wave) * (0.58 + uListening * 0.25 + uAmp * 0.2));",
    "  vec3 rimColor = mix(amberSilk, vec3(0.48, 0.96, 0.78), uSpeaking);",
    "  vec3 lightDir = normalize(vec3(-0.6, 0.85, 1.0));",
    "  float spec = pow(max(dot(reflect(-lightDir, normalize(vNormal)), viewDir), 0.0), 18.0);",
    "  vec3 color = plasma + rimColor * fresnel * (0.72 + uAmp * 0.35) + vec3(1.0, 0.96, 0.90) * spec * 0.26;",
    "  gl_FragColor = vec4(color, 0.96);",
    "}"
  ].join("\n");

  function resolveSize(container, opts) {
    var rect = container.getBoundingClientRect ? container.getBoundingClientRect() : null;
    var w = Math.max(
      container.clientWidth || 0,
      container.clientHeight || 0,
      rect ? Math.round(rect.width) : 0,
      (opts && typeof opts.size === "number" ? opts.size : 0)
    );
    return w >= 24 ? w : 140;
  }

  function loadThree() {
    if (window.THREE) {
      return Promise.resolve(window.THREE);
    }
    if (threePromise) {
      return threePromise;
    }
    threePromise = new Promise(function (resolve) {
      var script = document.createElement("script");
      script.src = LOCAL_THREE_URL;
      script.async = true;
      script.onload = function () {
        resolve(window.THREE || null);
      };
      script.onerror = function () {
        resolve(null);
      };
      document.head.appendChild(script);
    });
    return threePromise;
  }

  function create2DRenderer(container, opts) {
    var canvas = document.createElement("canvas");
    var size = resolveSize(container, opts);
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.borderRadius = "9999px";
    canvas.style.display = "block";
    container.innerHTML = "";
    container.appendChild(canvas);

    var ctx = canvas.getContext("2d");
    var state = (opts && opts.state) || "idle";
    var amplitude = opts && typeof opts.amplitude === "number" ? opts.amplitude : 0.14;
    var lite = Boolean(opts && opts.lite);
    var rafId = 0;
    var phase = 0;
    var disposed = false;

    var ro = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(function () {
        var nextSz = resolveSize(container, opts);
        if (nextSz !== size) {
          size = nextSz;
          canvas.width = size * dpr;
          canvas.height = size * dpr;
        }
      });
      ro.observe(container);
    }

    function frame() {
      if (disposed) return;
      phase += state === "idle" ? 0.025 : 0.065;
      var w = canvas.width;
      var h = canvas.height;
      var cx = w / 2;
      var cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      var baseR = Math.min(w, h) * 0.34;
      var pulse = Math.sin(phase) * (0.04 + amplitude * 0.08) * Math.min(w, h);
      var grad = ctx.createRadialGradient(
        cx - baseR * 0.28,
        cy - baseR * 0.28,
        baseR * 0.12,
        cx,
        cy,
        baseR + pulse + baseR * 0.35
      );
      if (state === "speaking") {
        grad.addColorStop(0, "#6EE7B7");
        grad.addColorStop(0.45, "#0E9F6E");
        grad.addColorStop(1, "#14244B");
      } else if (state === "listening") {
        grad.addColorStop(0, "#FDBA74");
        grad.addColorStop(0.5, "#F26419");
        grad.addColorStop(1, "#1E3A8A");
      } else {
        grad.addColorStop(0, "#93C5FD");
        grad.addColorStop(0.52, "#3B82F6");
        grad.addColorStop(1, "#14244B");
      }

      ctx.beginPath();
      var points = lite ? 32 : 56;
      for (var i = 0; i <= points; i++) {
        var theta = (i / points) * Math.PI * 2;
        var ripple =
          Math.sin(theta * 3 + phase * 1.4) * (1.8 + amplitude * 4.2) * dpr +
          Math.cos(theta * 5 - phase * 1.1) * (1.2 + amplitude * 2.5) * dpr;
        var r = baseR + (lite ? ripple * 0.3 : ripple);
        var x = cx + Math.cos(theta) * r;
        var y = cy + Math.sin(theta) * r;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      ctx.ellipse(
        cx,
        cy,
        baseR * 1.18,
        baseR * 0.42,
        phase * 0.18,
        0,
        Math.PI * 2
      );
      ctx.strokeStyle =
        state === "speaking"
          ? "rgba(110, 231, 183, 0.55)"
          : "rgba(253, 186, 116, 0.52)";
      ctx.lineWidth = Math.max(1.2, 1.5 * dpr);
      ctx.stroke();

      if (!lite) {
        rafId = requestAnimationFrame(frame);
      }
    }

    frame();
    return {
      update: function (nextOpts) {
        if (nextOpts.state) state = nextOpts.state;
        if (typeof nextOpts.amplitude === "number") amplitude = nextOpts.amplitude;
        if (typeof nextOpts.lite === "boolean") {
          var prev = lite;
          lite = nextOpts.lite;
          if (prev && !lite && !disposed) {
            rafId = requestAnimationFrame(frame);
          }
        }
        if (lite) frame();
      },
      destroy: function () {
        disposed = true;
        if (ro) ro.disconnect();
        if (rafId) cancelAnimationFrame(rafId);
        container.innerHTML = "";
      }
    };
  }

  function createWebGLRenderer(THREE, container, opts) {
    var size = resolveSize(container, opts);
    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "high-performance" });
    } catch (_err) {
      return create2DRenderer(container, opts);
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(size, size, false);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.borderRadius = "9999px";
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    var scene = new THREE.Scene();
    // Generous FOV=36 at z=4.9 guarantees displaced plasma + halo never clip viewport edges
    var camera = new THREE.PerspectiveCamera(36, 1, 0.1, 50);
    camera.position.z = 4.9;

    var uniforms = {
      uTime: { value: 0 },
      uAmp: { value: opts && typeof opts.amplitude === "number" ? opts.amplitude : 0.14 },
      uListening: { value: opts && opts.state === "listening" ? 1.0 : 0.0 },
      uSpeaking: { value: opts && opts.state === "speaking" ? 1.0 : 0.0 }
    };

    var geo = new THREE.SphereGeometry(0.92, 64, 64);
    var mat = new THREE.ShaderMaterial({
      uniforms: uniforms,
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      transparent: true
    });
    var sphere = new THREE.Mesh(geo, mat);
    scene.add(sphere);

    var ringGeo = new THREE.TorusGeometry(1.16, 0.013, 16, 96);
    var ringMat = new THREE.MeshBasicMaterial({
      color: 0xfdba74,
      transparent: true,
      opacity: 0.44
    });
    var ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.x = 1.18;
    ring.rotation.y = 0.25;
    scene.add(ring);

    var state = (opts && opts.state) || "idle";
    var amplitude = uniforms.uAmp.value;
    var lite = Boolean(opts && opts.lite);
    var disposed = false;
    var rafId = 0;
    var t = 0;

    var ro = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(function () {
        if (disposed) return;
        var nextSz = resolveSize(container, opts);
        if (nextSz !== size && nextSz >= 24) {
          size = nextSz;
          renderer.setSize(size, size, false);
        }
      });
      ro.observe(container);
    }

    function animate() {
      if (disposed) return;
      t += state === "idle" ? 0.018 : 0.036;
      uniforms.uTime.value = t;
      uniforms.uAmp.value += (amplitude - uniforms.uAmp.value) * 0.18;
      var targetListen = state === "listening" ? 1.0 : 0.0;
      var targetSpeak = state === "speaking" ? 1.0 : 0.0;
      uniforms.uListening.value += (targetListen - uniforms.uListening.value) * 0.12;
      uniforms.uSpeaking.value += (targetSpeak - uniforms.uSpeaking.value) * 0.12;

      sphere.rotation.y += state === "idle" ? 0.005 : 0.012;
      ring.rotation.z += state === "speaking" ? 0.014 : 0.006;
      ringMat.color.setHex(
        state === "speaking" ? 0x6ee7b7 : (state === "listening" ? 0xf97316 : 0xfdba74)
      );

      var breath = 1.0 + Math.sin(t * 2.0) * (state === "idle" ? 0.025 : 0.055);
      sphere.scale.set(breath, breath, breath);
      renderer.render(scene, camera);

      if (!lite) {
        rafId = requestAnimationFrame(animate);
      }
    }

    animate();
    return {
      update: function (nextOpts) {
        if (nextOpts.state) state = nextOpts.state;
        if (typeof nextOpts.amplitude === "number") amplitude = nextOpts.amplitude;
        if (typeof nextOpts.lite === "boolean") {
          var prev = lite;
          lite = nextOpts.lite;
          if (prev && !lite && !disposed) {
            rafId = requestAnimationFrame(animate);
          }
        }
        if (lite) animate();
      },
      destroy: function () {
        disposed = true;
        if (ro) ro.disconnect();
        if (rafId) cancelAnimationFrame(rafId);
        geo.dispose();
        mat.dispose();
        ringGeo.dispose();
        ringMat.dispose();
        renderer.dispose();
        container.innerHTML = "";
      }
    };
  }

  function mountById(id, container, options) {
    if (!container) return false;
    var key = id || container.id || ("vaanisetu_orb_" + instances.size);
    container.id = key;
    var existing = instances.get(key);
    if (existing) {
      existing.destroy();
      instances.delete(key);
    }
    var opts = Object.assign({ state: "idle", amplitude: 0.14, lite: false }, pendingOpts.get(key) || {}, options || {});
    var placeholder = create2DRenderer(container, opts);
    instances.set(key, placeholder);
    if (!opts.lite) {
      loadThree().then(function (THREE) {
        var cur = instances.get(key);
        if (!THREE || cur !== placeholder) return;
        var latestOpts = Object.assign({}, opts, pendingOpts.get(key) || {});
        placeholder.destroy();
        var webgl = createWebGLRenderer(THREE, container, latestOpts);
        instances.set(key, webgl);
      });
    }
    return true;
  }

  function updateProp(id, patch) {
    var next = Object.assign({}, pendingOpts.get(id) || {}, patch || {});
    pendingOpts.set(id, next);
    var inst = instances.get(id);
    if (inst && inst.update) inst.update(patch);
  }

  // Canonical Dart JS-Interop object matching @JS('VaaniSetu3DOrb')
  window.VaaniSetu3DOrb = {
    mount: function (el, options) {
      if (!el) return false;
      return mountById(el.id, el, options || {});
    },
    setState: function (id, state) {
      updateProp(id, { state: state || "idle" });
    },
    setAmplitude: function (id, rms) {
      updateProp(id, { amplitude: typeof rms === "number" ? rms : 0.14 });
    },
    setMode: function (id, mode) {
      updateProp(id, { lite: mode === "lite" });
    },
    unmount: function (id) {
      pendingOpts.delete(id);
      var inst = instances.get(id);
      if (inst && inst.destroy) inst.destroy();
      instances.delete(id);
    }
  };

  // Compatibility alias
  window.vaaniSetuOrb = {
    mount: mountById,
    update: updateProp,
    unmount: window.VaaniSetu3DOrb.unmount
  };
})();
