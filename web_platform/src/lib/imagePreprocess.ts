import type { PreprocessWorkerResponse } from './imagePreprocess.worker';

export interface ImagePreprocessResult {
  file: File;
  optimized: boolean;
  originalBytes: number;
  outputBytes: number;
  originalWidth: number;
  originalHeight: number;
  outputWidth: number;
  outputHeight: number;
  savedPercent: number;
}

const RASTER_EXT_RE = /\.(jpe?g|png|webp|bmp)$/i;
const RASTER_MIMES = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/bmp']);

export function isPreprocessableRasterImage(file: File): boolean {
  const mime = String(file.type || '').toLowerCase();
  if (mime === 'image/svg+xml' || mime === 'image/gif') return false;
  if (RASTER_MIMES.has(mime)) return true;
  return RASTER_EXT_RE.test(file.name || '');
}

export function computeScaledDimensions(
  width: number,
  height: number,
  maxDim = 2400,
): { width: number; height: number; resized: boolean } {
  const longest = Math.max(width, height);
  if (longest <= maxDim || width <= 0 || height <= 0) {
    return { width, height, resized: false };
  }
  const scale = maxDim / longest;
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
    resized: true,
  };
}

export function shouldPreserveOriginalOcrPixels(
  width: number,
  height: number,
  resized: boolean,
  fileSize: number,
  maxUncompressedBytes: number,
): boolean {
  const longestSide = Math.max(width, height);
  const shortestSide = Math.max(1, Math.min(width, height));
  const aspectRatio = longestSide / shortestSide;
  // Tall mobile gallery screenshots (e.g. 1240x2772 phone screenshots with black letterbox bars)
  // must preserve raw pixels untouched so backend auto_crop_document_card() trims bars at native resolution.
  const isPhoneLetterboxScreenshot = aspectRatio >= 1.75 && shortestSide <= 1600 && fileSize <= 3_500_000;
  return (
    longestSide < 1200 ||
    isPhoneLetterboxScreenshot ||
    (!resized && fileSize <= maxUncompressedBytes)
  );
}

function buildOptimizedFile(original: File, blob: Blob): File {
  const extReplaced = (original.name || 'upload.jpg').replace(/\.(png|webp|bmp|jpeg|jpg)$/i, '') + '.jpg';
  return new File([blob], extReplaced, {
    type: blob.type || 'image/jpeg',
    lastModified: original.lastModified || Date.now(),
  });
}

function finalizeResult(
  original: File,
  raw: Omit<PreprocessWorkerResponse, 'id' | 'error'>,
): ImagePreprocessResult {
  if (!raw.optimized || !raw.blob) {
    return {
      file: original,
      optimized: false,
      originalBytes: original.size,
      outputBytes: original.size,
      originalWidth: raw.originalWidth,
      originalHeight: raw.originalHeight,
      outputWidth: raw.outputWidth,
      outputHeight: raw.outputHeight,
      savedPercent: 0,
    };
  }
  const outFile = buildOptimizedFile(original, raw.blob);
  const savedPct =
    original.size > 0
      ? Math.max(0, Math.round(((original.size - outFile.size) / original.size) * 100))
      : 0;
  return {
    file: outFile,
    optimized: true,
    originalBytes: original.size,
    outputBytes: outFile.size,
    originalWidth: raw.originalWidth,
    originalHeight: raw.originalHeight,
    outputWidth: raw.outputWidth,
    outputHeight: raw.outputHeight,
    savedPercent: savedPct,
  };
}

async function preprocessWithMainCanvas(
  file: File,
  maxDim: number,
  quality: number,
  maxUncompressedBytes: number,
): Promise<ImagePreprocessResult> {
  if (typeof createImageBitmap !== 'function' || typeof document === 'undefined') {
    return {
      file,
      optimized: false,
      originalBytes: file.size,
      outputBytes: file.size,
      originalWidth: 0,
      originalHeight: 0,
      outputWidth: 0,
      outputHeight: 0,
      savedPercent: 0,
    };
  }
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch {
    bitmap = await createImageBitmap(file);
  }
  try {
    const fit = computeScaledDimensions(bitmap.width, bitmap.height, maxDim);
    if (shouldPreserveOriginalOcrPixels(bitmap.width, bitmap.height, fit.resized, file.size, maxUncompressedBytes)) {
      return finalizeResult(file, {
        optimized: false,
        originalWidth: bitmap.width,
        originalHeight: bitmap.height,
        outputWidth: bitmap.width,
        outputHeight: bitmap.height,
        blob: null,
      });
    }
    const canvas = document.createElement('canvas');
    canvas.width = fit.width;
    canvas.height = fit.height;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      return finalizeResult(file, {
        optimized: false,
        originalWidth: bitmap.width,
        originalHeight: bitmap.height,
        outputWidth: bitmap.width,
        outputHeight: bitmap.height,
        blob: null,
      });
    }
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, fit.width, fit.height);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(bitmap, 0, 0, fit.width, fit.height);

    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
    if (!blob || (!fit.resized && blob.size >= file.size)) {
      return finalizeResult(file, {
        optimized: false,
        originalWidth: bitmap.width,
        originalHeight: bitmap.height,
        outputWidth: bitmap.width,
        outputHeight: bitmap.height,
        blob: null,
      });
    }
    return finalizeResult(file, {
      optimized: true,
      originalWidth: bitmap.width,
      originalHeight: bitmap.height,
      outputWidth: fit.width,
      outputHeight: fit.height,
      blob,
    });
  } finally {
    bitmap.close();
  }
}

export async function preprocessImageForOcr(
  file: File,
  opts?: { maxDim?: number; quality?: number; maxUncompressedBytes?: number },
): Promise<ImagePreprocessResult> {
  const maxDim = opts?.maxDim ?? 2400;
  const quality = opts?.quality ?? 0.9;
  const maxUncompressedBytes = opts?.maxUncompressedBytes ?? 1_200_000;

  if (!isPreprocessableRasterImage(file)) {
    return {
      file,
      optimized: false,
      originalBytes: file.size,
      outputBytes: file.size,
      originalWidth: 0,
      originalHeight: 0,
      outputWidth: 0,
      outputHeight: 0,
      savedPercent: 0,
    };
  }

  if (typeof Worker !== 'undefined' && typeof OffscreenCanvas !== 'undefined') {
    try {
      const workerRes = await new Promise<PreprocessWorkerResponse>((resolve, reject) => {
        const worker = new Worker(new URL('./imagePreprocess.worker.ts', import.meta.url), {
          type: 'module',
        });
        const timer = setTimeout(() => {
          worker.terminate();
          reject(new Error('Image preprocess worker timed out'));
        }, 8000);
        worker.onmessage = (ev: MessageEvent<PreprocessWorkerResponse>) => {
          clearTimeout(timer);
          worker.terminate();
          resolve(ev.data);
        };
        worker.onerror = (ev) => {
          clearTimeout(timer);
          worker.terminate();
          reject(new Error(ev.message || 'Image preprocess worker error'));
        };
        worker.postMessage({ id: 1, file, maxDim, quality, maxUncompressedBytes });
      });
      if (!workerRes.error) {
        return finalizeResult(file, workerRes);
      }
    } catch {
      // Fallback cleanly to main-thread canvas when Worker execution is blocked
    }
  }

  try {
    return await preprocessWithMainCanvas(file, maxDim, quality, maxUncompressedBytes);
  } catch {
    return {
      file,
      optimized: false,
      originalBytes: file.size,
      outputBytes: file.size,
      originalWidth: 0,
      originalHeight: 0,
      outputWidth: 0,
      outputHeight: 0,
      savedPercent: 0,
    };
  }
}
