import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { WaveState, usePlatform } from '../../context/usePlatform';

export type AcousticVisualState = WaveState;

interface AcousticBridgeCanvasProps {
  variant?: 'hero' | 'orb' | 'hero-wave' | 'orb-only';
  waveState?: WaveState;
  visualState?: AcousticVisualState;
  audioLevel?: number;
  enable3D?: boolean;
  height?: number;
  className?: string;
}

const VERTEX_SHADER = `
  uniform float uTime;
  uniform float uAudio;
  uniform float uState;
  varying vec3 vNormal;
  varying vec3 vWorldPos;
  varying float vDisp;

  float waveField(vec3 p, float t) {
    float n1 = sin(p.x * 2.6 + t * 1.4) * cos(p.y * 2.4 - t * 1.1) * sin(p.z * 2.8 + t * 0.9);
    float n2 = sin(p.x * 5.2 - t * 2.1 + p.z * 3.1) * 0.35;
    return n1 + n2;
  }

  void main() {
    float energy = 0.055 + uAudio * 0.22 + (uState > 0.5 ? 0.06 : 0.0);
    float disp = waveField(normal, uTime) * energy;
    vDisp = disp;
    vec3 displaced = position + normal * disp;
    vec4 worldPosition = modelMatrix * vec4(displaced, 1.0);
    vWorldPos = worldPosition.xyz;
    vNormal = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
  }
`;

const FRAGMENT_SHADER = `
  uniform float uTime;
  uniform float uAudio;
  uniform float uState;
  uniform float uDark;
  varying vec3 vNormal;
  varying vec3 vWorldPos;
  varying float vDisp;

  void main() {
    vec3 viewDir = normalize(cameraPosition - vWorldPos);
    float fresnel = pow(1.0 - max(dot(normalize(vNormal), viewDir), 0.0), 2.5);

    vec3 indigo  = vec3(0.08, 0.16, 0.38);
    vec3 saffron = vec3(0.95, 0.40, 0.10);
    vec3 emerald = vec3(0.06, 0.72, 0.51);
    vec3 cobalt  = vec3(0.22, 0.46, 0.96);

    float mixA = clamp(0.5 + vDisp * 3.2 + sin(uTime * 0.8) * 0.15, 0.0, 1.0);
    vec3 baseCol = mix(indigo, cobalt, mixA);

    if (uState > 2.5) {
      baseCol = mix(baseCol, emerald, 0.48 + uAudio * 0.35);
    } else if (uState > 1.5) {
      baseCol = mix(baseCol, saffron, 0.44 + 0.24 * sin(uTime * 2.2));
    } else if (uState > 0.5) {
      baseCol = mix(baseCol, saffron, 0.58 + uAudio * 0.35);
    } else {
      baseCol = mix(baseCol, saffron, smoothstep(0.32, 0.95, mixA) * 0.52);
    }

    vec3 rimColor = mix(saffron, emerald, 0.5 + 0.5 * sin(uTime * 0.7));
    vec3 finalCol = baseCol + rimColor * fresnel * (1.18 + uAudio * 0.85);
    float alpha = mix(0.88, 0.98, fresnel);
    gl_FragColor = vec4(finalCol, alpha);
  }
`;

const STATE_NUM: Record<WaveState, number> = {
  idle: 0,
  listening: 1,
  translating: 2,
  speaking: 3,
};

export const AcousticBridgeCanvas: React.FC<AcousticBridgeCanvasProps> = ({
  variant = 'hero',
  waveState,
  visualState,
  audioLevel,
  enable3D,
  height = 280,
  className = '',
}) => {
  const { use3D, audio, theme, waveState: ctxWaveState } = usePlatform();
  const [webglFailed, setWebglFailed] = useState(false);

  const resolvedState: WaveState = visualState ?? waveState ?? ctxWaveState ?? 'idle';
  const resolvedVariant: 'hero' | 'orb' =
    variant === 'orb' || variant === 'orb-only' ? 'orb' : 'hero';
  const resolved3D = (enable3D ?? use3D) && !webglFailed;

  const containerRef = useRef<HTMLDivElement>(null);
  const stateRef = useRef({ resolvedState, audioLevel, resolved3D, theme });
  useEffect(() => {
    stateRef.current = { resolvedState, audioLevel, resolved3D, theme };
  }, [resolvedState, audioLevel, resolved3D, theme]);

  // HERO VARIANT: Lush, borderless multi-band kinetic waves behind floating capsule (0 occluded spheres)
  useEffect(() => {
    if (resolvedVariant !== 'hero') return;
    const host = containerRef.current;
    if (!host) return;

    const canvas = document.createElement('canvas');
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    canvas.dataset.testid = resolved3D ? 'vaanisetu-hero-wave-canvas' : 'vaanisetu-2d-canvas';
    host.replaceChildren(canvas);

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    let rafId = 0;
    let phase = 0;
    let smoothLevel = 0.14;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = host.getBoundingClientRect();
      const w = Math.max(300, rect.width || widthFallback());
      const h = Math.max(120, rect.height || height);
      canvas.width = Math.max(1, Math.floor(w * dpr));
      canvas.height = Math.max(1, Math.floor(h * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const widthFallback = () => (typeof window !== 'undefined' ? window.innerWidth : 1200);

    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(host);
    window.addEventListener('resize', resize);
    resize();

    const ribbons = [
      { amp: 48, freq: 0.0044, off: 0.0, w3d: 26, wLite: 9, alpha: 0.88, stops: ['#F26419', '#FB923C', '#EC4899', '#2563EB'] },
      { amp: 38, freq: 0.0058, off: 1.5, w3d: 18, wLite: 6, alpha: 0.74, stops: ['#10B981', '#38BDF8', '#6366F1', '#F26419'] },
      { amp: 28, freq: 0.0072, off: 3.1, w3d: 12, wLite: 4, alpha: 0.56, stops: ['#6366F1', '#F59E0B', '#10B981', '#EC4899'] },
    ];

    const render = () => {
      rafId = requestAnimationFrame(render);
      if (document.hidden) return;
      const rect = host.getBoundingClientRect();
      const w = Math.max(300, rect.width || widthFallback());
      const h = Math.max(120, rect.height || height);

      const { resolvedState: vs, audioLevel: propLvl, resolved3D: is3d } = stateRef.current;
      const liveEnergy = propLvl ?? audio.readNormalizedEnergy();
      const targetLevel =
        vs === 'listening'
          ? Math.max(0.32, liveEnergy)
          : vs === 'speaking'
            ? 0.58
            : vs === 'translating'
              ? 0.42
              : Math.max(0.14, liveEnergy * 0.4);
      smoothLevel += (targetLevel - smoothLevel) * 0.14;

      ctx.clearRect(0, 0, w, h);

      const speed = reducedMotion ? 0.004 : is3d ? (vs === 'listening' ? 0.05 : 0.02) : 0.009;
      phase += speed;
      const boost = 1 + Math.min(1, smoothLevel) * (vs === 'idle' ? 0.75 : 1.75);

      for (const r of ribbons) {
        const grad = ctx.createLinearGradient(0, 0, w, 0);
        grad.addColorStop(0.0, r.stops[0]);
        grad.addColorStop(0.35, r.stops[1]);
        grad.addColorStop(0.7, r.stops[2]);
        grad.addColorStop(1.0, r.stops[3]);

        ctx.beginPath();
        for (let x = 0; x <= w; x += 8) {
          const env = Math.sin((x / w) * Math.PI);
          const y =
            h * 0.52 +
            Math.sin(x * r.freq + phase + r.off) * r.amp * env * boost +
            Math.cos(x * r.freq * 0.55 - phase * 0.65) * 14 * env;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = grad;
        ctx.lineWidth = is3d ? r.w3d : r.wLite;
        ctx.globalAlpha = r.alpha;
        ctx.lineCap = 'round';
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    };
    render();

    return () => {
      cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener('resize', resize);
    };
  }, [resolvedVariant, resolved3D, audio, height]);

  // ORB VARIANT: High-subdivision Fresnel Liquid-Glass Plasma Orb + 22-node linguistic constellation
  useEffect(() => {
    if (resolvedVariant !== 'orb') return;
    const host = containerRef.current;
    if (!host) return;

    const mountLiteOrb = () => {
      const orbDiv = document.createElement('div');
      orbDiv.dataset.testid = 'vaanisetu-2d-canvas';
      orbDiv.className =
        'mx-auto h-36 w-36 rounded-full bg-gradient-to-tr from-[#14244B] via-[#F26419] to-[#10B981] opacity-95 shadow-2xl';
      host.replaceChildren(orbDiv);
    };

    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (!resolved3D || reducedMotion) {
      mountLiteOrb();
      return;
    }

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
    } catch {
      queueMicrotask(() => setWebglFailed(true));
      mountLiteOrb();
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.domElement.dataset.testid = 'vaanisetu-webgl-canvas';
    host.replaceChildren(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 40);
    camera.position.z = 4.35;

    const uniforms = {
      uTime: { value: 0 },
      uAudio: { value: 0.14 },
      uState: { value: 0 },
      uDark: { value: 0 },
    };

    const orbGeo = new THREE.SphereGeometry(0.98, 64, 64);
    const orbMat = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      uniforms,
      transparent: true,
    });
    const orb = new THREE.Mesh(orbGeo, orbMat);
    scene.add(orb);
    const orbit = new THREE.Group();
    const track = new THREE.TorusGeometry(1.19, 0.009, 5, 72);
    const enamel = new THREE.MeshBasicMaterial({ color: 0xd6a769, transparent: true, opacity: 0.72 });
    for (let i = 0; i < 4; i++) {
      const ring = new THREE.Mesh(track, enamel);
      ring.rotation.set(1 + i * 0.16, i * 0.42, i * 0.81);
      orbit.add(ring);
    }
    scene.add(orbit);

    const count = 22;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2;
      positions[i * 3] = Math.cos(a) * 1.48;
      positions[i * 3 + 1] = Math.sin(a * 2) * 0.22;
      positions[i * 3 + 2] = Math.sin(a) * 1.48;
    }
    const ptsGeo = new THREE.BufferGeometry();
    ptsGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const ptsMat = new THREE.PointsMaterial({ color: 0xf26419, size: 0.068, transparent: true, opacity: 0.9 });
    const ringPoints = new THREE.Points(ptsGeo, ptsMat);
    ringPoints.rotation.x = 0.32;
    scene.add(ringPoints);

    const resize = () => {
      if (!renderer) return;
      const rect = host.getBoundingClientRect();
      const s = Math.max(150, Math.min(rect.width || height, rect.height || height));
      renderer.setSize(s, s, false);
      renderer.domElement.style.width = `${s}px`;
      renderer.domElement.style.height = `${s}px`;
      renderer.domElement.style.margin = '0 auto';
      renderer.domElement.style.display = 'block';
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(host);
    window.addEventListener('resize', resize);
    resize();

    let rafId = 0;
    let lost = false;
    const clock = new THREE.Clock();
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      if (lost || document.hidden || !renderer) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const { resolvedState: vs, audioLevel: propLvl, theme: curTheme } = stateRef.current;
      const liveEnergy = propLvl ?? audio.readNormalizedEnergy();
      const targetLevel =
        vs === 'listening'
          ? Math.max(0.32, liveEnergy)
          : vs === 'speaking'
            ? 0.62
            : vs === 'translating'
              ? 0.44
              : 0.14;

      uniforms.uTime.value += dt;
      uniforms.uAudio.value += (targetLevel - uniforms.uAudio.value) * 0.16;
      uniforms.uState.value = STATE_NUM[vs];
      uniforms.uDark.value = curTheme === 'dark' ? 1 : 0;

      orb.rotation.y += dt * 0.3;
      ringPoints.rotation.y -= dt * 0.38;
      orbit.rotation.y += dt * (0.08 + uniforms.uAudio.value * 0.2);
      renderer.render(scene, camera);
    };
    animate();

    const onLost = (e: Event) => {
      e.preventDefault();
      lost = true;
      cancelAnimationFrame(rafId);
    };
    const onRestored = () => {
      lost = false;
      animate();
    };
    renderer.domElement.addEventListener('webglcontextlost', onLost, false);
    renderer.domElement.addEventListener('webglcontextrestored', onRestored, false);

    return () => {
      cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener('resize', resize);
      renderer?.domElement.removeEventListener('webglcontextlost', onLost);
      renderer?.domElement.removeEventListener('webglcontextrestored', onRestored);
      orbGeo.dispose();
      orbMat.dispose();
      ptsGeo.dispose();
      track.dispose();
      enamel.dispose();
      ptsMat.dispose();
      renderer?.dispose();
    };
  }, [resolvedVariant, resolved3D, audio, height]);

  const posClass = className.includes('absolute') || className.includes('fixed') ? '' : 'relative';

  return (
    <div
      ref={containerRef}
      className={`${posClass} flex w-full items-center justify-center overflow-hidden ${className}`.trim()}
      style={{ height: `${height}px` }}
      aria-label={`VaaniSetu 3D acoustic bridge (${resolved3D ? 'WebGL' : 'Lite 2D'})`}
    />
  );
};

export default AcousticBridgeCanvas;
