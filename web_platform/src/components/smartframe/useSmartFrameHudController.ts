import { useCallback, useEffect, useRef, useState } from 'react';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import {
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
  resolveScenarioAnchorTranslation,
  resolveScenarioSubtitlePair,
} from '../../data/smartFrameScenarios';
import { usePlatform } from '../../context/usePlatform';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';
import {
  buildSmartFramePreviewResult,
  captureVideoOrCanvasBlob,
  resolveHudSubtitleSrcLang,
  sendHudPose6DofFrame,
} from './smartFrameHudHelpers';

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
  const lastPoseSentAtRef = useRef(0);

  const [cameraActive, setCameraActive] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);
  const [localScanning, setLocalScanning] = useState(false);
  const [liveTranslatedPreview, setLiveTranslatedPreview] = useState<{
    key: string;
    anchors: Record<string, string>;
    subtitle: string;
  } | null>(null);
  const [pushedSubtitle, setPushedSubtitle] = useState<{
    scenarioId: string;
    lang: string;
    srcTag: string;
    src: string;
    tx: string;
  } | null>(null);

  const langMeta = getLanguageMeta(targetLang);
  const langLabel = formatLanguageDisplayName(langMeta);
  const previewKey = `${scenario.id}:${targetLang}`;

  useEffect(() => {
    const code = targetLang.trim().toLowerCase();
    const hasAllStatic =
      Boolean(scenario.subtitleTranslations[code]) &&
      scenario.anchors.every((a) => Boolean(a.translations[code]));
    if (backendStatus !== 'live' || hasAllStatic || code === 'en') {
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const translateItems = async () => {
        try {
        const pairs = await Promise.all(
          scenario.anchors.map(async (anc) => {
            if (anc.translations[code]) return [anc.anchor_id, anc.translations[code] as string] as const;
            const res = await api.translateStudioText({ text: anc.source_text, src_lang: 'en', target_lang: code, mode: 'translate', domain: 'general', tone: 'neutral' }, controller.signal);
            return [anc.anchor_id, res.output_text || anc.source_text] as const;
          }),
        );
        const subRes =
          scenario.subtitleTranslations[code] ||
          (await api.translateStudioText({ text: scenario.subtitleTurnSample, src_lang: 'en', target_lang: code, mode: 'translate', domain: 'general', tone: 'neutral' }, controller.signal)).output_text;
        if (!controller.signal.aborted) {
          setLiveTranslatedPreview({ key: `${scenario.id}:${code}`, anchors: Object.fromEntries(pairs), subtitle: subRes || scenario.subtitleTurnSample });
        }
      } catch {
        // Fallback remains clean scenario translation lookup
      }
      };
      void translateItems();
    }, 120);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [api, backendStatus, scenario, targetLang]);

  const subtitlePair = resolveScenarioSubtitlePair(scenario, targetLang, langMeta);
  const defaultSubtitleTx =
    (liveTranslatedPreview?.key === previewKey && liveTranslatedPreview.subtitle) ||
    subtitlePair.translatedText;

  const liveSubtitle =
    pushedSubtitle && pushedSubtitle.scenarioId === scenario.id && pushedSubtitle.lang === targetLang
      ? { srcTag: pushedSubtitle.srcTag, src: pushedSubtitle.src, tx: pushedSubtitle.tx }
      : { srcTag: subtitlePair.sourceLangLabel, src: subtitlePair.sourceText, tx: defaultSubtitleTx };

  const previewAnchors: SmartFrameAnchor[] = scenario.anchors.map((a) => ({
    anchor_id: a.anchor_id,
    bbox: a.bbox,
    source_text: a.source_text,
    translated_text:
      (liveTranslatedPreview?.key === previewKey && liveTranslatedPreview.anchors[a.anchor_id]) ||
      resolveScenarioAnchorTranslation(a, targetLang, langMeta),
    confidence: 0.96,
    z_depth_m: a.z_depth_m,
  }));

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

  const handleScanFrame = async () => {
    setLocalScanning(true);
    audio.ensureContext();
    try {
      const blob = await captureVideoOrCanvasBlob(cameraActive, videoRef.current, canvasRef.current, scenario);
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

    const preview = buildSmartFramePreviewResult(scenario, targetLang, langMeta, previewAnchors);
    onAnalysisResult(preview.result);
    preview.logs.forEach((l) => onPushSyncLog(l.tag, l.msg));
  };

  const toggleHudSocket = () => {
    if (wsConnected && hudWsRef.current) {
      hudWsRef.current.close();
      hudWsRef.current = null;
      setWsConnected(false);
      return;
    }
    if (backendStatus !== 'live' || !backendWs) {
      onPushSyncLog('Q-AR Nexus', 'Live GPU WS unavailable; running interactive HUD simulation.');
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
            srcTag: subtitlePair.sourceLangLabel,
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
    const srcLangForWs = resolveHudSubtitleSrcLang(targetLang, scenario);
    if (wsConnected && hudWsRef.current?.readyState === WebSocket.OPEN) {
      hudWsRef.current.send(
        JSON.stringify({
          type: 'subtitle_turn',
          text: subtitlePair.sourceText,
          src_lang: srcLangForWs,
          speaker_label: bridgeRoomCode ? `Room ${bridgeRoomCode}` : 'Wearer Mic',
          speak: false,
        }),
      );
      return;
    }
    setPushedSubtitle({
      scenarioId: scenario.id,
      lang: targetLang,
      srcTag: subtitlePair.sourceLangLabel,
      src: subtitlePair.sourceText,
      tx: defaultSubtitleTx,
    });
    onPushSyncLog('Q-Translate AI', `Simulated Q-Translate turn -> ${langLabel}`);
  };

  const sendPose6Dof = useCallback((pose: { yaw: number; pitch: number; roll: number }) => {
    const now = performance.now();
    if (now - lastPoseSentAtRef.current < 50) return;
    if (sendHudPose6DofFrame(hudWsRef.current, pose)) {
      lastPoseSentAtRef.current = now;
    }
  }, []);

  return {
    videoRef,
    canvasRef,
    cameraActive,
    wsConnected,
    localScanning,
    liveSubtitle,
    previewAnchors,
    langMeta,
    toggleCamera,
    toggleHudSocket,
    handleScanFrame,
    triggerSubtitleTurn,
    sendPose6Dof,
  };
}
