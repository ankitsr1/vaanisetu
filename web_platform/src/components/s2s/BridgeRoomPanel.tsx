import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Copy, Mic, QrCode, Radio, Send, Square, Users, Volume2 } from 'lucide-react';
import { LANGUAGES_23, formatDropdownLanguageLabel, getLanguageMeta } from '../../data/languages';
import { usePlatform } from '../../context/usePlatform';
import { buildQrSvgPath } from '../../lib/qrSvg';

interface RoomSeat {
  id: string;
  name: string;
  lang: string;
  native_name: string;
}

interface RoomTurn {
  turn_id: string;
  speaker_name: string;
  src_lang: string;
  src_text: string;
  target_lang: string;
  translated_text: string;
  audio_wav_b64?: string;
  dedup_note: string;
}

function buildPreviewSeatAndTurn(name: string, lang: string): { seats: RoomSeat[]; turns: RoomTurn[] } {
  const meta = getLanguageMeta(lang);
  const peerLang = lang === 'ta' ? 'hi' : 'ta';
  return {
    seats: [
      { id: 'host_preview', name: name || 'Host', lang, native_name: meta.nativeName },
      { id: 'guest_preview', name: 'Meera (Nurse)', lang: peerLang, native_name: peerLang === 'hi' ? 'हिन्दी' : 'தமிழ்' },
    ],
    turns: [{
      turn_id: 'preview_1',
      speaker_name: 'Meera (Nurse)',
      src_lang: peerLang,
      src_text: peerLang === 'hi' ? 'कृपया OPD काउंटर 3 पर आएं।' : 'தயவுசெய்து OPD கவுண்டர் 3 க்கு வரவும்.',
      target_lang: lang,
      translated_text: `(${meta.nativeName}) Please proceed to OPD counter 3 for your consultation.`,
      dedup_note: 'O(1) Group: 2 langs / 2 seats (Preview)',
    }],
  };
}

export const BridgeRoomPanel: React.FC<{ initialRoomCode?: string }> = ({ initialRoomCode = '' }) => {
  const { targetLang, hometownLabel, backendWs, backendStatus, api, audio, toast } = usePlatform();
  const [roomTitle, setRoomTitle] = useState('OPD & Citizen Helpdesk Room');
  const [myName, setMyName] = useState('Ankit');
  const [customLang, setCustomLang] = useState<string | null>(null);
  const [roomCode, setRoomCode] = useState(initialRoomCode);
  const [joinCodeOverride, setJoinCodeOverride] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [participants, setParticipants] = useState<RoomSeat[]>([]);
  const [turns, setTurns] = useState<RoomTurn[]>([]);
  const [draftText, setDraftText] = useState('');
  const [roomMicActive, setRoomMicActive] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  const myLang = customLang ?? targetLang;
  const joinCode = joinCodeOverride ?? initialRoomCode;

  useEffect(() => () => { wsRef.current?.close(); wsRef.current = null; }, []);

  const inviteUrl = roomCode ? `https://vaanisetu.pages.dev/products/speech-to-speech?room=${encodeURIComponent(roomCode)}` : '';
  const qr = useMemo(() => (inviteUrl ? buildQrSvgPath(inviteUrl) : null), [inviteUrl]);
  const activeCode = roomCode || joinCode;

  const connectRoomWs = (code: string, name: string, lang: string) => {
    const cleanCode = code.trim().toUpperCase();
    if (!cleanCode) return;
    if (backendStatus === 'live' && backendWs) {
      wsRef.current?.close();
      const ws = new WebSocket(`${backendWs}/api/v1/rooms/${encodeURIComponent(cleanCode)}/ws?name=${encodeURIComponent(name)}&lang=${encodeURIComponent(lang)}`);
      ws.binaryType = 'arraybuffer';
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        if (typeof ev.data !== 'string') return;
        try {
          const msg = JSON.parse(ev.data) as Record<string, unknown>;
          if (msg.type === 'room_ready' || msg.type === 'room_state') {
            setConnected(true);
            setRoomCode(String(msg.room_code || cleanCode));
            if (Array.isArray(msg.participants)) {
              setParticipants(msg.participants.map((p) => {
                const row = p as Record<string, unknown>;
                return { id: String(row.id || ''), name: String(row.name || 'Guest'), lang: String(row.lang || lang), native_name: String(row.native_name || String(row.lang || lang)) };
              }));
            }
          } else if (msg.type === 'room_turn') {
            const dedup = (msg.group_dedup_metrics as Record<string, unknown> | undefined) ?? {};
            const turn: RoomTurn = {
              turn_id: String(msg.turn_id || Date.now()),
              speaker_name: String(msg.speaker_name || 'Speaker'),
              src_lang: String(msg.src_lang || 'auto'),
              src_text: String(msg.src_text || ''),
              target_lang: String(msg.target_lang || lang),
              translated_text: String(msg.translated_text || ''),
              audio_wav_b64: String(msg.audio_wav_b64 || ''),
              dedup_note: `O(1) Group: ${String(dedup.unique_target_langs || 1)} lang(s) / ${String(dedup.total_listeners || 1)} seat(s)`,
            };
            setTurns((prev) => [turn, ...prev.slice(0, 19)]);
            if (turn.audio_wav_b64) { audio.ensureContext(); audio.playBase64Wav(turn.audio_wav_b64); }
          } else if (msg.type === 'error') toast(String(msg.detail || 'Bridge Room closed'));
        } catch { toast('Invalid Bridge Room frame received'); }
      };
      ws.onclose = (ev) => {
        setConnected(false);
        setRoomMicActive(false);
        if (ev.code === 4008) toast('Room full: maximum 8 seats reached');
      };
      return;
    }
    const seed = buildPreviewSeatAndTurn(name, lang);
    setRoomCode(cleanCode);
    setJoinCodeOverride(cleanCode);
    setConnected(true);
    setParticipants(seed.seats);
    setTurns(seed.turns);
  };

  const handleCreateRoom = async () => {
    const cleanName = myName.trim() || 'Host';
    if (backendStatus === 'live') {
      try {
        const res = await api.createBridgeRoom({ host_name: cleanName, host_lang: myLang, hometown: hometownLabel, title: roomTitle.trim() || 'Live Bridge Room' });
        setRoomCode(res.room_code);
        setJoinCodeOverride(res.room_code);
        connectRoomWs(res.room_code, cleanName, myLang);
        toast(`Bridge Room ${res.room_code} ready — scan QR to join`);
      } catch (err) { toast(err instanceof Error ? `Create room failed: ${err.message}` : 'Unable to create Bridge Room'); }
      return;
    }
    connectRoomWs('VS-OPD4', cleanName, myLang);
    toast('Preview Bridge Room VS-OPD4 active');
  };

  const handleJoinRoom = () => {
    const code = joinCode.trim().toUpperCase();
    if (!/^VS-[A-Z2-9]{4}$/.test(code)) { toast('Enter a valid 6-character code (e.g. VS-OPD4)'); return; }
    connectRoomWs(code, myName.trim() || 'Guest', myLang);
  };

  const sendRoomText = (raw?: string) => {
    const text = (raw ?? draftText).trim();
    if (!text) return;
    if (!raw) setDraftText('');
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'text', text, src_lang: myLang, speak: true }));
      return;
    }
    const meta = getLanguageMeta(myLang);
    setTurns((prev) => [{
      turn_id: String(Date.now()),
      speaker_name: myName.trim() || 'Host',
      src_lang: myLang,
      src_text: text,
      target_lang: myLang,
      translated_text: `(${meta.nativeName}) ${text}`,
      dedup_note: `O(1) Group: 1 lang / ${Math.max(1, participants.length)} seats (Preview)`,
    }, ...prev]);
  };

  const toggleRoomMic = async () => {
    if (roomMicActive) {
      audio.stopMicCapture();
      setRoomMicActive(false);
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: 'flush', speak: true }));
      return;
    }
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      try {
        await audio.startMicCapture((pcm) => { if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(pcm); });
        setRoomMicActive(true);
      } catch (err) { toast(err instanceof Error ? `Mic failed: ${err.message}` : 'Mic unavailable'); }
      return;
    }
    sendRoomText('Please confirm my railway platform and ticket berth.');
  };

  const copyInvite = async () => {
    if (!inviteUrl) return;
    try { await navigator.clipboard.writeText(inviteUrl); toast(`Copied invite link for ${roomCode}`); }
    catch { toast('Clipboard unavailable — copy the link shown below'); }
  };

  return (
    <section className="vs-card mt-8 p-6" data-testid="bridge-rooms-panel">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Multilingual QR Bridge Rooms · 2–8 Live Seats · O(1) Language-Group Caching
          </span>
          <h2 className="font-display mt-1 text-2xl sm:text-3xl" style={{ color: 'var(--ink-primary)' }}>
            Speak in Your Language. Everyone Hears Their Own.
          </h2>
        </div>
        <span className="font-mono-tabular inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
          <Radio className="h-3.5 w-3.5" /> {connected ? `Connected · ${activeCode} (${participants.length}/8)` : 'RAM-Only · 0 B Stored'}
        </span>
      </div>

      <div className="grid gap-6 lg:grid-cols-[0.95fr_1.05fr]">
        <div className="rounded-2xl border p-4" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
          <div className="grid gap-2 sm:grid-cols-2">
            <input aria-label="Bridge room title" value={roomTitle} onChange={(e) => setRoomTitle(e.target.value)} placeholder="Room title (e.g. Hospital OPD)" className="vs-input text-xs" />
            <input aria-label="Your room display name" value={myName} onChange={(e) => setMyName(e.target.value)} placeholder="Your name" className="vs-input text-xs" />
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            <button type="button" data-testid="bridge-create-btn" onClick={() => void handleCreateRoom()} className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-white" style={{ background: 'var(--brand-saffron)' }}>
              <QrCode className="h-3.5 w-3.5" /> Create Live Bridge Room
            </button>
            <div className="flex flex-1 gap-1.5">
              <input aria-label="Join room code" value={joinCode} onChange={(e) => setJoinCodeOverride(e.target.value.toUpperCase())} placeholder="VS-XXXX" className="vs-input font-mono-tabular text-xs uppercase" />
              <button type="button" data-testid="bridge-join-btn" onClick={handleJoinRoom} className="rounded-xl border px-3 py-2 text-xs font-bold" style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>Join Room</button>
            </div>
          </div>

          {qr && (
            <div className="mt-4 flex flex-wrap items-center gap-4 rounded-xl border p-3.5" style={{ background: 'var(--bg-surface-solid)', borderColor: 'var(--border-hairline)' }}>
              <div className="rounded-lg bg-white p-2 shadow-sm">
                <svg data-testid="bridge-qr-svg" width={92} height={92} viewBox={`0 0 ${qr.viewBoxSize} ${qr.viewBoxSize}`} shapeRendering="crispEdges" aria-label={`QR invite for ${roomCode}`}>
                  <rect width={qr.viewBoxSize} height={qr.viewBoxSize} fill="#FFFFFF" />
                  <path d={qr.pathData} fill="#0E172E" />
                </svg>
              </div>
              <div className="min-w-0 flex-1">
                <div className="font-mono-tabular text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>Room Code: {roomCode}</div>
                <p className="mt-0.5 truncate text-[11px]" style={{ color: 'var(--ink-muted)' }}>{inviteUrl}</p>
                <button type="button" onClick={() => void copyInvite()} className="mt-2 inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-bold" style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
                  <Copy className="h-3 w-3" /> Copy Invite Link
                </button>
              </div>
            </div>
          )}

          <div className="mt-4">
            <label htmlFor="bridge-lang-select" className="mb-1 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>Your Spoken &amp; Listening Language in Room</label>
            <select id="bridge-lang-select" value={myLang} onChange={(e) => { setCustomLang(e.target.value); if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: 'set_lang', lang: e.target.value })); }} className="vs-select text-xs">
              {LANGUAGES_23.map((l) => <option key={l.code} value={l.code}>{formatDropdownLanguageLabel(l)}</option>)}
            </select>
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-bold" style={{ color: 'var(--ink-muted)' }}><Users className="h-3 w-3" /> Seats:</span>
              {participants.length === 0 ? <span className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>Create or join a room to connect up to 8 speakers.</span> : participants.map((p) => (
                <span key={p.id} className="rounded-full border px-2.5 py-0.5 text-[11px] font-semibold" style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-primary)' }}>{p.name} ({p.native_name})</span>
              ))}
            </div>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border p-4" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
          <div className="mb-3 flex gap-2">
            <input aria-label="Broadcast room phrase" value={draftText} onChange={(e) => setDraftText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') sendRoomText(); }} placeholder="Type a phrase to broadcast across all room languages..." className="vs-input flex-1 text-xs" />
            <button type="button" onClick={() => sendRoomText()} className="inline-flex items-center gap-1 rounded-xl px-3 py-2 text-xs font-bold text-white" style={{ background: 'var(--brand-saffron)' }}><Send className="h-3.5 w-3.5" /> Send</button>
            <button type="button" onClick={() => void toggleRoomMic()} className="inline-flex items-center gap-1 rounded-xl border px-3 py-2 text-xs font-bold" style={{ borderColor: roomMicActive ? '#EF4444' : 'var(--border-strong)', color: roomMicActive ? '#EF4444' : 'var(--ink-primary)' }}>
              {roomMicActive ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />} {roomMicActive ? 'Flush' : 'Speak'}
            </button>
          </div>
          <div className="max-h-60 space-y-2 overflow-y-auto pr-1">
            {turns.length === 0 ? (
              <div className="rounded-xl border p-4 text-center text-xs" style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}>Room transcript appears here live in each participant&apos;s own language (0 B stored).</div>
            ) : turns.map((t) => (
              <div key={t.turn_id} className="rounded-xl border p-3 text-xs" style={{ background: 'var(--bg-surface-solid)', borderColor: 'var(--border-hairline)' }}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold" style={{ color: 'var(--ink-primary)' }}>{t.speaker_name} · {t.src_lang.toUpperCase()} → {t.target_lang.toUpperCase()}</span>
                  <span className="font-mono-tabular text-[10px]" style={{ color: 'var(--brand-emerald)' }}>{t.dedup_note}</span>
                </div>
                <div className="mt-1 text-sm font-bold" style={{ color: 'var(--ink-primary)' }}>{t.translated_text}</div>
                <div className="mt-0.5 flex items-center justify-between text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                  <span className="truncate">Original: {t.src_text}</span>
                  {t.audio_wav_b64 && <button type="button" onClick={() => { audio.ensureContext(); audio.playBase64Wav(t.audio_wav_b64!); }} className="inline-flex shrink-0 items-center gap-1 font-bold" style={{ color: 'var(--brand-saffron)' }}><Volume2 className="h-3 w-3" /> 24 kHz</button>}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
};
