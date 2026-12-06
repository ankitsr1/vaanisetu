import { useCallback, useEffect, useRef, useState } from 'react';
import { getLanguageMeta } from '../../data/languages';
import { SmartFrameScenarioSpec, drawScenarioCanvas } from '../../data/smartFrameScenarios';
import { usePlatform } from '../../context/usePlatform';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';

interface UseHudControllerArgs {
  scenario: SmartFrameScenarioSpec;
  targetLang: string;
  bridgeRoomCode: string;
  piiMask: boolean;
  onAnalysisResult: (res: SmartFrameAnalysisResponse) => void;
  onPushSyncLog: (tag: string, msg: string) => void;
}

export function useSmartFrameHudController({
  scenario,
  targetLang,
  bridgeRoomCode,
  piiMask,
  onAnalysisResult,
  onPushSyncLog,
}: UseHudControllerArgs) {
  const { api, audio, backendStatus, backendWs, toast } = usePlatform();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const hudWsRef = useRef<WebSocket | null>(null);

  const [cameraActive, setCameraActive] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);
  const [localScanning, setLocalScanning] = useState(false);
  const [pushedSubtitle, setPushedSubtitle] = useState<{
    scenarioId: string;
    lang: string;
    src: string;
    tx: string;
  } | null>(null);

  const langMeta = getLanguageMeta(targetLang);
  const firstAnc = scenario.anchors[0];
  const liveSubtitle =
    pushedSubtitle && pushedSubtitle.scenarioId === scenario.id && pushedSubtitle.lang === targetLang
      ? { src: pushedSubtitle.src, tx: pushedSubtitle.tx }
      : {
          src: scenario.subtitleTurnSample,
          tx:
            firstAnc?.translations[targetLang] ??
            firstAnc?.translations.hi ??
            `(${langMeta.nativeName}) ${scenario.subtitleTurnSample}`,
        };

  useEffect(() => {
    if (!cameraActive && canvasRef.current) {
      drawScenarioCanvas(canvasRef.current, scenario);
    }
  }, [cameraActive, scenario]);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCameraActive(false);
  }, []);

  useEffect(() => {
    return () => {
      stopCamera();
      hudWsRef.current?.close();
      hudWsRef.current = null;
    };
  }, [stopCamera]);

  const toggleCamera = async () => {
    if (cameraActive) {
      stopCamera();
      onPushSyncLog('Q-Vision AI', 'Live webcam paused; interactive POV canvas active.');
      return;
    }
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        toast('Browser webcam API unavailable; keeping interactive POV HUD canvas.');
        return;
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 960 }, height: { ideal: 540 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await Promise.resolve(videoRef.current.play()).catch(() => undefined);
      }
      setCameraActive(true);
      onPushSyncLog('Q-Vision AI', 'Live optical webcam stream locked (0 B saved to disk).');
    } catch {
      toast('Camera permission unavailable — using high-contrast interactive POV canvas.');
      onPushSyncLog('Q-Vision AI', 'Camera permission denied; switched seamlessly to POV scene.');
    }
  };

  const captureFrameBlob = (): Promise<Blob | null> =>
    new Promise((resolve) => {
      const work = document.createElement('canvas');
      work.width = 960;
      work.height = 540;
      const ctx = work.getContext?.('2d');
      if (!ctx || typeof work.toBlob !== 'function') {
        resolve(null);
        return;
      }
      if (cameraActive && videoRef.current && videoRef.current.readyState >= 2) {
        ctx.drawImage(videoRef.current, 0, 0, work.width, work.height);
      } else if (canvasRef.current) {
        drawScenarioCanvas(canvasRef.current, scenario);
        ctx.drawImage(canvasRef.current, 0, 0, work.width, work.height);
      }
      work.toBlob((blob) => resolve(blob), 'image/jpeg', 0.85);
    });

  const handleScanFrame = async () => {
    setLocalScanning(true);
    audio.ensureContext();
    try {
      const blob = await captureFrameBlob();
      if (wsConnected && hudWsRef.current?.readyState === WebSocket.OPEN && blob) {
        const buf = await blob.arrayBuffer();
        hudWsRef.current.send(buf);
        onPushSyncLog('Q-AR Nexus', `Streamed ${Math.round(buf.byteLength / 1024)} KiB via WS /hud`);
        return;
      }
      if (backendStatus === 'live' && blob) {
        const liveRes = await api.analyzeSmartFrame(blob, {
          targetLang,
          scenario: scenario.id,
          redactPii: piiMask,
          speakCue: false,
        });
        onAnalysisResult(liveRes);
        liveRes.ar_cog_sync_log?.forEach((l) => onPushSyncLog(l.tag, l.msg));
        toast(`Q-Vision locked ${liveRes.ocr_anchors.length} anchors (${liveRes.stage_ms.total_ms} ms)`);
        return;
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Frame scan fell back to preview.');
    } finally {
      setLocalScanning(false);
    }

    const previewAnchors: SmartFrameAnchor[] = scenario.anchors.map((a) => ({
      anchor_id: a.anchor_id,
      bbox: a.bbox,
      source_text: a.source_text,
      translated_text: a.translations[targetLang] ?? a.translations.hi ?? `(${langMeta.nativeName}) ${a.source_text}`,
      confidence: 0.96,
      z_depth_m: a.z_depth_m,
    }));
    const previewLogs = [
      { tag: 'Q-Vision AI', msg: `POV simulation locked ${previewAnchors.length} anchors (0 B disk)` },
      { tag: 'Q-Translate AI', msg: `Aligned signage into ${langMeta.name} (${langMeta.nativeName})` },
      { tag: 'Q-AR Nexus', msg: `Interactive POV preview refreshed for ${scenario.shortLabel}` },
    ];
    onAnalysisResult({
      scenario: scenario.id,
      detected_format: 'jpg',
      target_lang: targetLang,
      target_language_name: langMeta.name,
      ocr_engine: 'interactive_hud_preview',
      objects: scenario.detectedObjects,
      ocr_anchors: previewAnchors,
      spatial_cues: [
        {
          cue_id: 'cue_preview',
          severity: scenario.id === 'industrial' ? 'warning' : 'ok',
          title: `${scenario.badge} · Spatial Lock`,
          detail: previewAnchors[0]?.translated_text ?? scenario.subtitle,
        },
      ],
      scene_summary: previewAnchors.map((a) => a.source_text).join(' | '),
      translated_summary: previewAnchors.map((a) => a.translated_text).join(' | '),
      redacted_count: scenario.id === 'medical_opd' ? 1 : 0,
      stage_ms: { preprocess_ms: 4.2, detect_ms: 8.6, ocr_ms: 48.0, mt_ms: 36.0, total_ms: 96.8 },
      bytes_stored_on_disk: 0,
      ar_cog_sync_log: previewLogs,
    });
    previewLogs.forEach((l) => onPushSyncLog(l.tag, l.msg));
  };

  const toggleHudSocket = () => {
    if (wsConnected && hudWsRef.current) {
      hudWsRef.current.close();
      hudWsRef.current = null;
      setWsConnected(false);
      return;
    }
    if (backendStatus !== 'live' || !backendWs) {
      onPushSyncLog('Q-AR Nexus', 'Live RTX WS unavailable; running interactive HUD simulation.');
      return;
    }
    try {
      const ws = new WebSocket(
        `${backendWs}/api/v1/smart-frame/hud?target_lang=${encodeURIComponent(targetLang)}&scenario=${encodeURIComponent(scenario.id)}&redact_pii=${piiMask ? 'true' : 'false'}`,
      );
      hudWsRef.current = ws;
      ws.onopen = () => {
        setWsConnected(true);
        onPushSyncLog('Q-AR Nexus', 'Connected live WS /api/v1/smart-frame/hud (256 KiB cap).');
      };
      ws.onmessage = (ev) => {
        if (typeof ev.data !== 'string') return;
        const msg = JSON.parse(ev.data) as Record<string, unknown>;
        if (msg.type === 'hud_frame') {
          onAnalysisResult(msg as unknown as SmartFrameAnalysisResponse);
          onPushSyncLog('SYNC_COMPLETE', 'HUD WS frame anchors locked.');
        } else if (msg.type === 'hud_subtitle') {
          setPushedSubtitle({
            scenarioId: scenario.id,
            lang: targetLang,
            src: String(msg.src_text || ''),
            tx: String(msg.translated_text || ''),
          });
        }
      };
      ws.onclose = () => {
        setWsConnected(false);
        hudWsRef.current = null;
      };
    } catch {
      setWsConnected(false);
    }
  };

  const triggerSubtitleTurn = () => {
    if (wsConnected && hudWsRef.current?.readyState === WebSocket.OPEN) {
      hudWsRef.current.send(
        JSON.stringify({
          type: 'subtitle_turn',
          text: scenario.subtitleTurnSample,
          src_lang: 'en',
          speaker_label: bridgeRoomCode ? `Room ${bridgeRoomCode}` : 'Wearer Mic',
          speak: false,
        }),
      );
      return;
    }
    const tx = firstAnc?.translations[targetLang] ?? firstAnc?.translations.hi ?? `[${langMeta.nativeName}] ${scenario.subtitleTurnSample}`;
    setPushedSubtitle({ scenarioId: scenario.id, lang: targetLang, src: scenario.subtitleTurnSample, tx });
    onPushSyncLog('Q-Translate AI', `Simulated Q-Translate turn -> ${langMeta.name}`);
  };

  return {
    videoRef,
    canvasRef,
    cameraActive,
    wsConnected,
    localScanning,
    liveSubtitle,
    langMeta,
    toggleCamera,
    toggleHudSocket,
    handleScanFrame,
    triggerSubtitleTurn,
  };
}
