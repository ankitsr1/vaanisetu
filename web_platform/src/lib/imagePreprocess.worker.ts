export interface PreprocessWorkerRequest {
  id: number;
  file: File;
  maxDim: number;
  quality: number;
  maxUncompressedBytes: number;
}

export interface PreprocessWorkerResponse {
  id: number;
  optimized: boolean;
  originalWidth: number;
  originalHeight: number;
  outputWidth: number;
  outputHeight: number;
  blob: Blob | null;
  error?: string;
}

function computeFit(width: number, height: number, maxDim: number): { width: number; height: number; resized: boolean } {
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

self.onmessage = async (event: MessageEvent<PreprocessWorkerRequest>) => {
  const { id, file, maxDim, quality, maxUncompressedBytes } = event.data;
  try {
    let bitmap: ImageBitmap;
    try {
      bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    } catch {
      bitmap = await createImageBitmap(file);
    }
    try {
      const origW = bitmap.width;
      const origH = bitmap.height;
      const fit = computeFit(origW, origH, maxDim);
      if (!fit.resized && file.size <= maxUncompressedBytes) {
        const res: PreprocessWorkerResponse = {
          id,
          optimized: false,
          originalWidth: origW,
          originalHeight: origH,
          outputWidth: origW,
          outputHeight: origH,
          blob: null,
        };
        self.postMessage(res);
        return;
      }

      const canvas = new OffscreenCanvas(fit.width, fit.height);
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        const res: PreprocessWorkerResponse = {
          id,
          optimized: false,
          originalWidth: origW,
          originalHeight: origH,
          outputWidth: origW,
          outputHeight: origH,
          blob: null,
        };
        self.postMessage(res);
        return;
      }
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, fit.width, fit.height);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(bitmap, 0, 0, fit.width, fit.height);

      const blob = await canvas.convertToBlob({ type: 'image/jpeg', quality });
      if (!fit.resized && blob.size >= file.size) {
        const res: PreprocessWorkerResponse = {
          id,
          optimized: false,
          originalWidth: origW,
          originalHeight: origH,
          outputWidth: origW,
          outputHeight: origH,
          blob: null,
        };
        self.postMessage(res);
        return;
      }
      const res: PreprocessWorkerResponse = {
        id,
        optimized: true,
        originalWidth: origW,
        originalHeight: origH,
        outputWidth: fit.width,
        outputHeight: fit.height,
        blob,
      };
      self.postMessage(res);
    } finally {
      bitmap.close();
    }
  } catch (err) {
    const res: PreprocessWorkerResponse = {
      id,
      optimized: false,
      originalWidth: 0,
      originalHeight: 0,
      outputWidth: 0,
      outputHeight: 0,
      blob: null,
      error: err instanceof Error ? err.message : 'Worker image preprocess failed',
    };
    self.postMessage(res);
  }
};
