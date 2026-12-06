// Zero-dependency ISO/IEC 18004 QR Code generator (Byte mode, ECC Level M, Versions 1..8)

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i += 1) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i += 1) {
    GF_EXP[i] = GF_EXP[i - 255];
  }
})();

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree: number): number[] {
  let poly = [1];
  for (let i = 0; i < degree; i += 1) {
    const next = new Array<number>(poly.length + 1).fill(0);
    const factor = GF_EXP[i];
    for (let j = 0; j < poly.length; j += 1) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function rsRemainder(data: number[], ecCount: number): number[] {
  const gen = rsGeneratorPoly(ecCount);
  const res = new Array<number>(ecCount).fill(0);
  for (const byte of data) {
    const factor = byte ^ res.shift()!;
    res.push(0);
    for (let i = 0; i < ecCount; i += 1) {
      res[i] ^= gfMul(gen[i + 1], factor);
    }
  }
  return res;
}

interface QrVersionSpec {
  version: number;
  maxBytes: number;
  align: number[];
  blocks: Array<[number, number]>; // [totalCodewords, dataCodewords]
  versionBits?: number;
}

const QR_M_SPECS: QrVersionSpec[] = [
  { version: 1, maxBytes: 14, align: [], blocks: [[26, 16]] },
  { version: 2, maxBytes: 26, align: [6, 18], blocks: [[44, 28]] },
  { version: 3, maxBytes: 42, align: [6, 22], blocks: [[70, 44]] },
  { version: 4, maxBytes: 62, align: [6, 26], blocks: [[50, 32], [50, 32]] },
  { version: 5, maxBytes: 84, align: [6, 30], blocks: [[67, 43], [67, 43]] },
  { version: 6, maxBytes: 106, align: [6, 34], blocks: [[43, 27], [43, 27], [43, 27], [43, 27]] },
  { version: 7, maxBytes: 122, align: [6, 22, 38], blocks: [[49, 31], [49, 31], [49, 31], [49, 31]], versionBits: 0x7c94 },
  { version: 8, maxBytes: 152, align: [6, 24, 42], blocks: [[60, 38], [60, 38], [61, 39], [61, 39]], versionBits: 0x85bc },
];

const FORMAT_INFO_M = [0x5412, 0x5125, 0x5e7c, 0x5b4b, 0x45f9, 0x40ce, 0x4f97, 0x4aa0];

function maskBit(maskPattern: number, r: number, c: number): boolean {
  switch (maskPattern) {
    case 0:
      return (r + c) % 2 === 0;
    case 1:
      return r % 2 === 0;
    case 2:
      return c % 3 === 0;
    case 3:
      return (r + c) % 3 === 0;
    case 4:
      return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5:
      return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6:
      return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    default:
      return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
  }
}

function placeFinder(grid: number[][], r0: number, c0: number): void {
  const n = grid.length;
  for (let dr = -1; dr <= 7; dr += 1) {
    for (let dc = -1; dc <= 7; dc += 1) {
      const r = r0 + dr;
      const c = c0 + dc;
      if (r < 0 || c < 0 || r >= n || c >= n) continue;
      const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
      const isBorder = inBox && (dr === 0 || dr === 6 || dc === 0 || dc === 6);
      const isCenter = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
      grid[r][c] = isBorder || isCenter ? 1 : 0;
    }
  }
}

function placeAlignment(grid: number[][], positions: number[]): void {
  for (const r of positions) {
    for (const c of positions) {
      if (grid[r][c] !== -1) continue;
      for (let dr = -2; dr <= 2; dr += 1) {
        for (let dc = -2; dc <= 2; dc += 1) {
          const onEdge = Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0);
          grid[r + dr][c + dc] = onEdge ? 1 : 0;
        }
      }
    }
  }
}

function writeFormatAndVersion(grid: number[][], maskId: number, spec: QrVersionSpec): void {
  const n = grid.length;
  const bits = FORMAT_INFO_M[maskId];
  for (let i = 0; i < 15; i += 1) {
    const val = (bits >> i) & 1;
    if (i < 6) grid[i][8] = val;
    else if (i < 8) grid[i + 1][8] = val;
    else grid[n - 15 + i][8] = val;

    if (i < 8) grid[8][n - i - 1] = val;
    else if (i < 9) grid[8][15 - i] = val;
    else grid[8][15 - i - 1] = val;
  }
  grid[n - 8][8] = 1;

  if (spec.versionBits !== undefined) {
    for (let i = 0; i < 18; i += 1) {
      const val = (spec.versionBits >> i) & 1;
      const r = Math.floor(i / 3);
      const c = (i % 3) + n - 8 - 3;
      grid[r][c] = val;
      grid[c][r] = val;
    }
  }
}

function encodeCodewords(payloadBytes: Uint8Array, spec: QrVersionSpec): number[] {
  const totalData = spec.blocks.reduce((acc, b) => acc + b[1], 0);
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i -= 1) bits.push((val >> i) & 1);
  };

  pushBits(0b0100, 4); // Byte mode indicator
  pushBits(payloadBytes.length, 8); // Versions 1..9 byte length uses 8 bits
  for (const b of payloadBytes) pushBits(b, 8);
  const maxBits = totalData * 8;
  pushBits(0, Math.min(4, maxBits - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);

  const dataBytes: number[] = [];
  for (let i = 0; i < bits.length; i += 8) {
    let val = 0;
    for (let k = 0; k < 8; k += 1) val = (val << 1) | bits[i + k];
    dataBytes.push(val);
  }
  const pads = [0xec, 0x11];
  for (let p = 0; dataBytes.length < totalData; p += 1) {
    dataBytes.push(pads[p % 2]);
  }

  let offset = 0;
  const dcBlocks: number[][] = [];
  const ecBlocks: number[][] = [];
  for (const [tot, dataLen] of spec.blocks) {
    const dc = dataBytes.slice(offset, offset + dataLen);
    offset += dataLen;
    dcBlocks.push(dc);
    ecBlocks.push(rsRemainder(dc, tot - dataLen));
  }

  const out: number[] = [];
  const maxDataLen = Math.max(...dcBlocks.map((b) => b.length));
  for (let i = 0; i < maxDataLen; i += 1) {
    for (const blk of dcBlocks) {
      if (i < blk.length) out.push(blk[i]);
    }
  }
  const maxEcLen = Math.max(...ecBlocks.map((b) => b.length));
  for (let i = 0; i < maxEcLen; i += 1) {
    for (const blk of ecBlocks) {
      if (i < blk.length) out.push(blk[i]);
    }
  }
  return out;
}

function penaltyScore(grid: number[][]): number {
  const n = grid.length;
  let score = 0;
  let dark = 0;
  for (let r = 0; r < n; r += 1) {
    let runR = 1;
    let runC = 1;
    for (let c = 0; c < n; c += 1) {
      if (grid[r][c] === 1) dark += 1;
      if (c > 0) {
        if (grid[r][c] === grid[r][c - 1]) runR += 1;
        else {
          if (runR >= 5) score += 3 + (runR - 5);
          runR = 1;
        }
        if (grid[c][r] === grid[c - 1][r]) runC += 1;
        else {
          if (runC >= 5) score += 3 + (runC - 5);
          runC = 1;
        }
      }
      if (r < n - 1 && c < n - 1) {
        const s = grid[r][c] + grid[r][c + 1] + grid[r + 1][c] + grid[r + 1][c + 1];
        if (s === 0 || s === 4) score += 3;
      }
    }
    if (runR >= 5) score += 3 + (runR - 5);
    if (runC >= 5) score += 3 + (runC - 5);
  }
  const ratio = Math.abs((dark * 100) / (n * n) - 50);
  score += Math.floor(ratio / 5) * 10;
  return score;
}

export function buildQrMatrix(text: string): number[][] {
  const bytes = new TextEncoder().encode(text);
  const clipped = bytes.length > 152 ? bytes.slice(0, 152) : bytes;
  const spec = QR_M_SPECS.find((s) => clipped.length <= s.maxBytes) ?? QR_M_SPECS[QR_M_SPECS.length - 1];
  const size = spec.version * 4 + 17;
  const codewords = encodeCodewords(clipped, spec);

  const buildWithMask = (maskId: number): number[][] => {
    const grid = Array.from({ length: size }, () => new Array<number>(size).fill(-1));
    placeFinder(grid, 0, 0);
    placeFinder(grid, 0, size - 7);
    placeFinder(grid, size - 7, 0);
    placeAlignment(grid, spec.align);
    for (let i = 8; i < size - 8; i += 1) {
      if (grid[6][i] === -1) grid[6][i] = i % 2 === 0 ? 1 : 0;
      if (grid[i][6] === -1) grid[i][6] = i % 2 === 0 ? 1 : 0;
    }
    // Reserve format/version slots before zigzag placement
    for (let i = 0; i < 9; i += 1) {
      if (grid[8][i] === -1) grid[8][i] = 0;
      if (grid[i][8] === -1) grid[i][8] = 0;
    }
    for (let i = 0; i < 8; i += 1) {
      if (grid[8][size - 1 - i] === -1) grid[8][size - 1 - i] = 0;
      if (grid[size - 1 - i][8] === -1) grid[size - 1 - i][8] = 0;
    }
    if (spec.versionBits !== undefined) {
      for (let r = 0; r < 6; r += 1) {
        for (let c = size - 11; c < size - 8; c += 1) {
          grid[r][c] = 0;
          grid[c][r] = 0;
        }
      }
    }

    let bitIdx = 0;
    const totalBits = codewords.length * 8;
    let dir = -1;
    let row = size - 1;
    for (let col = size - 1; col > 0; col -= 2) {
      if (col === 6) col -= 1;
      while (true) {
        for (let dc = 0; dc < 2; dc += 1) {
          const c = col - dc;
          if (grid[row][c] === -1) {
            let bit = 0;
            if (bitIdx < totalBits) {
              bit = (codewords[Math.floor(bitIdx / 8)] >> (7 - (bitIdx % 8))) & 1;
              bitIdx += 1;
            }
            grid[row][c] = maskBit(maskId, row, c) ? bit ^ 1 : bit;
          }
        }
        row += dir;
        if (row < 0 || row >= size) {
          row -= dir;
          dir = -dir;
          break;
        }
      }
    }
    writeFormatAndVersion(grid, maskId, spec);
    return grid;
  };

  let bestGrid = buildWithMask(0);
  let bestScore = penaltyScore(bestGrid);
  for (let maskId = 1; maskId < 8; maskId += 1) {
    const candidate = buildWithMask(maskId);
    const sc = penaltyScore(candidate);
    if (sc < bestScore) {
      bestScore = sc;
      bestGrid = candidate;
    }
  }
  return bestGrid;
}

export function buildQrSvgPath(text: string, quietZone = 2): { viewBoxSize: number; pathData: string; modules: number } {
  const matrix = buildQrMatrix(text);
  const n = matrix.length;
  const parts: string[] = [];
  for (let r = 0; r < n; r += 1) {
    for (let c = 0; c < n; c += 1) {
      if (matrix[r][c] === 1) {
        parts.push(`M${c + quietZone},${r + quietZone}h1v1h-1z`);
      }
    }
  }
  return {
    viewBoxSize: n + quietZone * 2,
    pathData: parts.join(''),
    modules: n,
  };
}
