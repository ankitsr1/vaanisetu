import * as THREE from 'three';

export interface GlassesThemePalette {
  frameHex: number;
  accentHex: number;
  lensHex: number;
  lensEmissiveHex: number;
  sensorHex: number;
  beamHex: number;
  frameMetalness: number;
  frameRoughness: number;
  lensOpacity: number;
  lensEmissiveIntensity: number;
}

export interface SmartGlassesRigSceneRefs {
  frameMaterials: THREE.MeshStandardMaterial[];
  accentMaterials: THREE.MeshStandardMaterial[];
  lensMaterials: THREE.MeshPhysicalMaterial[];
  sensorMaterials: THREE.MeshStandardMaterial[];
  scanBeam: THREE.Mesh;
}

export function getGlassesPalette(theme: 'light' | 'dark'): GlassesThemePalette {
  if (theme === 'dark') {
    return {
      frameHex: 0x162038,
      accentHex: 0x334155,
      lensHex: 0x0ea5e9,
      lensEmissiveHex: 0x0ea5e9,
      sensorHex: 0xf26419,
      beamHex: 0x10b981,
      frameMetalness: 0.52,
      frameRoughness: 0.34,
      lensOpacity: 0.44,
      lensEmissiveIntensity: 0.38,
    };
  }
  return {
    frameHex: 0xdbe3ee,
    accentHex: 0x94a3b8,
    lensHex: 0x1e56d9,
    lensEmissiveHex: 0x38bdf8,
    sensorHex: 0xf26419,
    beamHex: 0x10b981,
    frameMetalness: 0.8,
    frameRoughness: 0.22,
    lensOpacity: 0.38,
    lensEmissiveIntensity: 0.24,
  };
}

export function sanitizeGlbUrl(rawUrl?: string): string | null {
  const trimmed = (rawUrl ?? '').trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('/')) {
    return trimmed.includes('..') ? null : trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'https:') return null;
    if (parsed.hostname === '127.0.0.1' || parsed.hostname === 'localhost') return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

function buildRoundedRectShape(cx: number, cy: number, w: number, h: number, r: number): THREE.Shape {
  const s = new THREE.Shape();
  const x0 = cx - w / 2;
  const y0 = cy - h / 2;
  s.moveTo(x0 + r, y0);
  s.lineTo(x0 + w - r, y0);
  s.quadraticCurveTo(x0 + w, y0, x0 + w, y0 + r);
  s.lineTo(x0 + w, y0 + h - r);
  s.quadraticCurveTo(x0 + w, y0 + h, x0 + w - r, y0 + h);
  s.lineTo(x0 + r, y0 + h);
  s.quadraticCurveTo(x0, y0 + h, x0, y0 + h - r);
  s.lineTo(x0, y0 + r);
  s.quadraticCurveTo(x0, y0, x0 + r, y0);
  return s;
}

export function applyPaletteToRefs(refs: SmartGlassesRigSceneRefs, theme: 'light' | 'dark'): void {
  const p = getGlassesPalette(theme);
  for (const m of refs.frameMaterials) {
    m.color.setHex(p.frameHex);
    m.metalness = p.frameMetalness;
    m.roughness = p.frameRoughness;
  }
  for (const m of refs.accentMaterials) {
    m.color.setHex(p.accentHex);
  }
  for (const m of refs.lensMaterials) {
    m.color.setHex(p.lensHex);
    m.emissive.setHex(p.lensEmissiveHex);
    m.emissiveIntensity = p.lensEmissiveIntensity;
    m.opacity = p.lensOpacity;
  }
  for (const m of refs.sensorMaterials) {
    m.color.setHex(p.sensorHex);
    m.emissive.setHex(p.sensorHex);
  }
}

export function createProceduralGlassesGroup(theme: 'light' | 'dark'): {
  hardwareGroup: THREE.Group;
  refs: SmartGlassesRigSceneRefs;
} {
  const p = getGlassesPalette(theme);
  const frameMat = new THREE.MeshStandardMaterial({
    color: p.frameHex,
    metalness: p.frameMetalness,
    roughness: p.frameRoughness,
  });
  const accentMat = new THREE.MeshStandardMaterial({
    color: p.accentHex,
    metalness: 0.72,
    roughness: 0.25,
  });
  const lensMat = new THREE.MeshPhysicalMaterial({
    color: p.lensHex,
    emissive: p.lensEmissiveHex,
    emissiveIntensity: p.lensEmissiveIntensity,
    transparent: true,
    opacity: p.lensOpacity,
    roughness: 0.08,
    metalness: 0.1,
    transmission: 0.35,
    side: THREE.DoubleSide,
  });
  const sensorMat = new THREE.MeshStandardMaterial({
    color: p.sensorHex,
    emissive: p.sensorHex,
    emissiveIntensity: 0.9,
    roughness: 0.2,
  });
  const beamMat = new THREE.MeshBasicMaterial({
    color: p.beamHex,
    transparent: true,
    opacity: 0.75,
    side: THREE.DoubleSide,
  });

  const hardwareGroup = new THREE.Group();
  const lensOffsets = [-0.82, 0.82];
  for (const xCenter of lensOffsets) {
    const outer = buildRoundedRectShape(xCenter, 0, 1.32, 0.88, 0.2);
    const inner = buildRoundedRectShape(xCenter, 0, 1.14, 0.7, 0.15);
    outer.holes.push(inner);
    const rimGeo = new THREE.ExtrudeGeometry(outer, {
      depth: 0.09,
      bevelEnabled: true,
      bevelThickness: 0.02,
      bevelSize: 0.02,
      bevelSegments: 2,
    });
    rimGeo.translate(0, 0, -0.045);
    hardwareGroup.add(new THREE.Mesh(rimGeo, frameMat));

    const lensGeo = new THREE.ShapeGeometry(inner);
    const lensMesh = new THREE.Mesh(lensGeo, lensMat);
    lensMesh.position.z = 0.005;
    hardwareGroup.add(lensMesh);
  }

  const bridgeCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.22, 0.14, 0.02),
    new THREE.Vector3(0, 0.22, 0.06),
    new THREE.Vector3(0.22, 0.14, 0.02),
  ]);
  hardwareGroup.add(new THREE.Mesh(new THREE.TubeGeometry(bridgeCurve, 16, 0.045, 10, false), accentMat));

  for (const side of [-1, 1]) {
    const templeCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(side * 1.48, 0.16, -0.02),
      new THREE.Vector3(side * 1.54, 0.15, -0.95),
      new THREE.Vector3(side * 1.5, 0.08, -1.78),
      new THREE.Vector3(side * 1.46, -0.18, -2.05),
    ]);
    hardwareGroup.add(new THREE.Mesh(new THREE.TubeGeometry(templeCurve, 24, 0.048, 10, false), frameMat));
    const hinge = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.14, 0.16), accentMat);
    hinge.position.set(side * 1.48, 0.16, -0.02);
    hardwareGroup.add(hinge);
  }

  const camHousing = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.14, 0.2), accentMat);
  camHousing.position.set(1.52, 0.22, 0.03);
  hardwareGroup.add(camHousing);

  const sensorLed = new THREE.Mesh(new THREE.SphereGeometry(0.038, 16, 16), sensorMat);
  sensorLed.position.set(1.53, 0.23, 0.14);
  hardwareGroup.add(sensorLed);

  const scanBeam = new THREE.Mesh(new THREE.PlaneGeometry(2.75, 0.036), beamMat);
  scanBeam.position.set(0, 0, 0.09);
  scanBeam.visible = false;
  hardwareGroup.add(scanBeam);

  return {
    hardwareGroup,
    refs: {
      frameMaterials: [frameMat],
      accentMaterials: [accentMat],
      lensMaterials: [lensMat],
      sensorMaterials: [sensorMat],
      scanBeam,
    },
  };
}

export function disposeObject3DTree(root: THREE.Object3D): void {
  root.traverse((obj) => {
    if (obj instanceof THREE.Mesh) {
      obj.geometry.dispose();
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of mats) {
        m.dispose();
      }
    }
  });
}

export async function tryLoadGlbIntoRig(
  rawUrl: string,
  hardwareHolder: THREE.Group,
  isDisposed: () => boolean,
): Promise<boolean> {
  const safeUrl = sanitizeGlbUrl(rawUrl);
  if (!safeUrl) return false;
  try {
    const mod = await import('three/examples/jsm/loaders/GLTFLoader.js');
    if (isDisposed()) return false;
    const loader = new mod.GLTFLoader();
    const gltf = await loader.loadAsync(safeUrl);
    if (isDisposed()) {
      disposeObject3DTree(gltf.scene);
      return false;
    }
    const box = new THREE.Box3().setFromObject(gltf.scene);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 0.001);
    const scale = 3.1 / maxDim;
    gltf.scene.scale.setScalar(scale);
    gltf.scene.position.set(-center.x * scale, -center.y * scale, -center.z * scale);
    while (hardwareHolder.children.length > 0) {
      const child = hardwareHolder.children[0];
      hardwareHolder.remove(child);
      disposeObject3DTree(child);
    }
    hardwareHolder.add(gltf.scene);
    return true;
  } catch {
    return false;
  }
}
