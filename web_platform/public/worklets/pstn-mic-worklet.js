/* Same-origin AudioWorkletProcessor replacing deprecated ScriptProcessorNode. */
class VaaniSetuMicCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._batchSize = 2048;
    this._buffer = new Float32Array(this._batchSize);
    this._offset = 0;
  }

  process(inputs) {
    const firstInput = inputs && inputs[0];
    const channel = firstInput && firstInput[0];
    if (!channel || channel.length === 0) {
      return true;
    }
    let readIdx = 0;
    while (readIdx < channel.length) {
      const remaining = this._batchSize - this._offset;
      const take = Math.min(remaining, channel.length - readIdx);
      this._buffer.set(channel.subarray(readIdx, readIdx + take), this._offset);
      this._offset += take;
      readIdx += take;
      if (this._offset >= this._batchSize) {
        const out = this._buffer;
        this.port.postMessage(out.buffer, [out.buffer]);
        this._buffer = new Float32Array(this._batchSize);
        this._offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('vaanisetu-mic-capture', VaaniSetuMicCaptureProcessor);
