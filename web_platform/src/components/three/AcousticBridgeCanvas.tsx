import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { WaveState, usePlatform } from '../../context/PlatformContext';

interface AcousticBridgeCanvasProps {
  waveState?: WaveState;
  height?: number;
  variant?: 'hero-wave' | 'orb-only';
}

const AcousticBridgeCanvas: React.FC<AcousticBridgeCanvasProps> = ({
  waveState = 'idle',
  height = 280,
  variant = 'hero-wave',
}) => {
  const { use3D, audio, theme } = usePlatform();
  const mountRef = useRef<HTMLDivElement | null>(null);
  const wave2dRef = useRef<HTMLCanvasElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const effective3D = use3D && !webglFailed;

  // Lightweight Canvas 2D fallback (Lite mode or test/headless software fallback)
  useEffect(() => {
    if (effective3D) return;
    const canvas = wave2dRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let rafId = 0;
    let phase = 0;
    let level = 0.14;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, rect.width * dpr);
      canvas.height = Math.max(1, rect.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener('resize', resize);

    const draw = () => {
      rafId = requestAnimationFrame(draw);
      if (document.hidden) return;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      ctx.clearRect(0, 0, w, h);

      const liveE = audio.readNormalizedEnergy();
      const target =
        waveState === 'listening'
          ? Math.max(0.28, liveE)
          : waveState === 'speaking'
            ? 0.56
            : waveState === 'translating'
              ? 0.4
              : 0.14;
      level += (target - level) * 0.14;
      phase += waveState === 'idle' ? 0.016 : 0.042;

      const ribbons = [
        { amp: 40, freq: 0.0055, off: 0, colors: ['#F26419', '#FB923C', '#EC4899'], lw: 9, alpha: 0.85 },
        { amp: 32, freq: 0.007, off: 1.5, colors: ['#10B981', '#38BDF8', '#2563EB'], lw: 6, alpha: 0.72 },
        { amp: 24, freq: 0.0085, off: 3.1, colors: ['#6366F1', '#F26419', '#FBBF24'], lw: 4, alpha: 0.52 },
      ];

      ribbons.forEach((r) => {
        const g = ctx.createLinearGradient(0, 0, w, 0);
        g.addColorStop(0, r.colors[0]);
        g.addColorStop(0.5, r.colors[1]);
        g.addColorStop(1, r.colors[2]);
        ctx.beginPath();
        const boost = 1 + level * 1.8;
        for (let x = 0; x <= w; x += 6) {
          const env = Math.sin((x / Math.max(1, w)) * Math.PI);
          const y =
            h * 0.5 +
            Math.sin(x * r.freq + phase + r.off) * r.amp * env * boost +
            Math.cos(x * r.freq * 0.5 - phase * 0.6) * 12 * env;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = g;
        ctx.lineWidth = r.lw;
        ctx.globalAlpha = r.alpha;
        ctx.lineCap = 'round';
        ctx.stroke();
      });
      ctx.globalAlpha = 1;
    };
    draw();

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
    };
  }, [effective3D, audio, waveState]);

  // Self-hosted Three.js WebGL Volumetric Acoustic Ribbon + Orb
  useEffect(() => {
    if (!effective3D) return;
    const container = mountRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
    } catch {
      setWebglFailed(true);
      return;
    }

    const width = Math.max(300, container.clientWidth);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(width, height);
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.domElement.dataset.testid = 'vaanisetu-webgl-canvas';
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 100);
    camera.position.set(0, 0.25, variant === 'orb-only' ? 4.2 : 5.4);

    const ambientLight = new THREE.AmbientLight(0xffffff, theme === 'dark' ? 1.15 : 1.35);
    scene.add(ambientLight);
    const saffronLight = new THREE.PointLight(0xf26419, 3.2, 20);
    saffronLight.position.set(-2.5, 1.8, 3.2);
    scene.add(saffronLight);
    const indigoLight = new THREE.PointLight(0x2563eb, 2.8, 20);
    indigoLight.position.set(2.5, -1.2, 3.2);
    scene.add(indigoLight);

    // Central Iridescent Liquid-Glass Acoustic Sphere
    const orbGeo = new THREE.IcosahedronGeometry(variant === 'orb-only' ? 1.05 : 0.76, 4);
    const basePositions = Float32Array.from(orbGeo.attributes.position.array);
    const orbMat = new THREE.MeshPhysicalMaterial({
      color: theme === 'dark' ? 0x1e3a8a : 0x2563eb,
      emissive: 0xf26419,
      emissiveIntensity: 0.34,
      roughness: 0.18,
      metalness: 0.25,
      transmission: 0.35,
      clearcoat: 1.0,
      clearcoatRoughness: 0.12,
    });
    const orbMesh = new THREE.Mesh(orbGeo, orbMat);
    scene.add(orbMesh);

    // Golden Orbital Bridge Ring
    const ringGeo = new THREE.TorusGeometry(variant === 'orb-only' ? 1.48 : 1.12, 0.025, 16, 96);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.72 });
    const ringMesh = new THREE.Mesh(ringGeo, ringMat);
    ringMesh.rotation.x = Math.PI * 0.36;
    scene.add(ringMesh);

    // Flowing Multi-Strand Spatial Ribbons (Hero-Wave Variant)
    const ribbonLines: Array<{ line: THREE.Line; pts: THREE.Vector3[]; phase: number; amp: number }> = [];
    if (variant === 'hero-wave') {
      const palette = [0xf26419, 0x10b981, 0x3b82f6];
      palette.forEach((hex, idx) => {
        const pts = Array.from({ length: 72 }, (_, i) => new THREE.Vector3((i / 71 - 0.5) * 11.5, 0, -0.4 * idx));
        const geo = new THREE.BufferGeometry().setFromPoints(pts);
        const mat = new THREE.LineBasicMaterial({ color: hex, transparent: true, opacity: 0.78 - idx * 0.12 });
        const line = new THREE.Line(geo, mat);
        scene.add(line);
        ribbonLines.push({ line, pts, phase: idx * 1.45, amp: 0.62 - idx * 0.1 });
      });
    }

    let lost = false;
    const handleLost = (e: Event) => {
      e.preventDefault();
      lost = true;
    };
    const handleRestored = () => {
      lost = false;
    };
    renderer.domElement.addEventListener('webglcontextlost', handleLost);
    renderer.domElement.addEventListener('webglcontextrestored', handleRestored);

    const onResize = () => {
      if (!container) return;
      const w = Math.max(300, container.clientWidth);
      camera.aspect = w / height;
      camera.updateProjectionMatrix();
      renderer.setSize(w, height);
    };
    window.addEventListener('resize', onResize);

    let rafId = 0;
    let t = 0;
    let smoothLevel = 0.15;

    const animate = () => {
      rafId = requestAnimationFrame(animate);
      if (lost || document.hidden) return;

      const energy = audio.readNormalizedEnergy();
      const targetLevel =
        waveState === 'listening'
          ? Math.max(0.32, energy)
          : waveState === 'speaking'
            ? 0.62
            : waveState === 'translating'
              ? 0.44
              : 0.14;
      smoothLevel += (targetLevel - smoothLevel) * 0.14;
      t += waveState === 'idle' ? 0.018 : 0.045;

      // Color shift across states
      if (waveState === 'listening') {
        orbMat.emissive.setHex(0xf26419);
      } else if (waveState === 'speaking') {
        orbMat.emissive.setHex(0x10b981);
      } else if (waveState === 'translating') {
        orbMat.emissive.setHex(0x6366f1);
      } else {
        orbMat.emissive.setHex(0xf26419);
      }
      orbMat.emissiveIntensity = 0.25 + smoothLevel * 0.85;

      const posAttr = orbGeo.attributes.position;
      for (let i = 0; i < posAttr.count; i++) {
        const bx = basePositions[i * 3];
        const by = basePositions[i * 3 + 1];
        const bz = basePositions[i * 3 + 2];
        const wave = 1 + Math.sin(bx * 3.1 + t * 1.8) * Math.cos(by * 3.1 + t) * (0.045 + smoothLevel * 0.14);
        posAttr.setXYZ(i, bx * wave, by * wave, bz * wave);
      }
      posAttr.needsUpdate = true;
      orbMesh.rotation.y += 0.008 + smoothLevel * 0.02;
      ringMesh.rotation.z += 0.012 + smoothLevel * 0.025;

      ribbonLines.forEach((rb, rIdx) => {
        const pos = rb.line.geometry.attributes.position;
        for (let i = 0; i < rb.pts.length; i++) {
          const x = (i / (rb.pts.length - 1) - 0.5) * 11.5;
          const env = Math.sin((i / (rb.pts.length - 1)) * Math.PI);
          const y =
            Math.sin(x * 1.15 + t * 1.4 + rb.phase) * rb.amp * env * (1 + smoothLevel * 1.45) +
            Math.cos(x * 0.65 - t * 0.9 + rIdx) * 0.14 * env;
          pos.setY(i, y);
        }
        pos.needsUpdate = true;
      });

      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', onResize);
      renderer.domElement.removeEventListener('webglcontextlost', handleLost);
      renderer.domElement.removeEventListener('webglcontextrestored', handleRestored);
      orbGeo.dispose();
      orbMat.dispose();
      ringGeo.dispose();
      ringMat.dispose();
      ribbonLines.forEach((r) => {
        r.line.geometry.dispose();
        (r.line.material as THREE.Material).dispose();
      });
      renderer.dispose();
    };
  }, [effective3D, height, variant, audio, waveState, theme]);

  return (
    <div
      className="relative w-full overflow-hidden"
      style={{ height: `${height}px` }}
      aria-label={`VaaniSetu 3D acoustic bridge (${effective3D ? 'WebGL' : 'Lite 2D'})`}
    >
      {effective3D ? (
        <div ref={mountRef} className="h-full w-full" />
      ) : (
        <canvas ref={wave2dRef} className="h-full w-full" data-testid="vaanisetu-2d-canvas" />
      )}
    </div>
  );
};

export default AcousticBridgeCanvas;
