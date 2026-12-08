export interface ParsedSseEvent {
  event: string;
  data: string;
}

export interface ConsumeSseOptions {
  signal?: AbortSignal;
  drainGraceMs?: number;
}

function parseRawSseBlock(rawBlock: string): ParsedSseEvent | null {
  let event = 'message';
  const dataLines: string[] = [];
  for (const line of rawBlock.split(/\r?\n/)) {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim() || 'message';
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (dataLines.length === 0) return null;
  return { event, data: dataLines.join('\n') };
}

function isTerminalSseEvent(evt: ParsedSseEvent): boolean {
  if (evt.event === 'complete' || evt.event === 'completed' || evt.event === 'done' || evt.event === 'error') {
    return true;
  }
  try {
    const parsed = JSON.parse(evt.data) as { stage?: string };
    return parsed.stage === 'completed';
  } catch {
    return false;
  }
}

/**
 * Consume an SSE Response stream cleanly to HTTP EOF after terminal completion
 * so Chromium never logs trailing net::ERR_ABORTED errors on stream teardown.
 */
export async function consumeSseStreamCleanly(
  response: Response,
  onEvent: (evt: ParsedSseEvent) => void,
  options?: ConsumeSseOptions,
): Promise<void> {
  const signal = options?.signal;
  const drainGraceMs = Math.max(50, options?.drainGraceMs ?? 1500);
  if (!response.body || typeof response.body.getReader !== 'function') {
    return;
  }

  const reader = response.body.getReader();
  let sawTerminal = false;
  let streamDone = false;

  const onAbort = () => {
    if (!sawTerminal) {
      void reader.cancel();
    }
  };

  if (signal?.aborted) {
    void reader.cancel();
    throw new DOMException('Aborted', 'AbortError');
  }
  signal?.addEventListener('abort', onAbort, { once: true });

  const decoder = new TextDecoder();
  let buffer = '';

  const dispatchBlock = (raw: string): boolean => {
    const parsed = parseRawSseBlock(raw);
    if (!parsed) return false;
    if (isTerminalSseEvent(parsed)) {
      sawTerminal = true;
      signal?.removeEventListener('abort', onAbort);
    }
    onEvent(parsed);
    return sawTerminal;
  };

  try {
    while (!streamDone) {
      if (signal?.aborted && !sawTerminal) {
        throw new DOMException('Aborted', 'AbortError');
      }
      const { value, done } = await reader.read();
      streamDone = Boolean(done);
      if (value) {
        buffer += decoder.decode(value, { stream: !streamDone });
      }
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() || '';
      for (const block of parts) {
        if (dispatchBlock(block)) {
          break;
        }
      }
      if (sawTerminal) {
        break;
      }
    }

    if (!sawTerminal && buffer.trim()) {
      dispatchBlock(buffer);
      buffer = '';
    }

    if (sawTerminal && !streamDone) {
      const deadline = Date.now() + drainGraceMs;
      while (!streamDone && Date.now() < deadline) {
        const remaining = Math.max(1, deadline - Date.now());
        const readOrTimeout = await Promise.race([
          reader.read().then((res) => ({ kind: 'read' as const, res })),
          new Promise<{ kind: 'timeout' }>((resolve) =>
            setTimeout(() => resolve({ kind: 'timeout' }), remaining),
          ),
        ]);
        if (readOrTimeout.kind === 'timeout' || readOrTimeout.res.done) {
          streamDone = true;
          break;
        }
      }
    }
  } finally {
    signal?.removeEventListener('abort', onAbort);
    reader.releaseLock();
  }
}
