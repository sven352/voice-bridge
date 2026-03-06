/**
 * Audio utilities — AudioContext setup, PCM conversion, audio worklet helpers.
 */

/**
 * Create an AudioContext configured for our pipeline.
 */
export function createAudioContext(sampleRate = 24000): AudioContext {
  return new AudioContext({ sampleRate });
}

/**
 * Convert Float32Array from Web Audio API to PCM16 bytes for server.
 */
export function float32ToPcm16(float32: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(float32.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return buffer;
}

/**
 * Convert PCM16 bytes from server to Float32Array for Web Audio playback.
 */
export function pcm16ToFloat32(pcm16: ArrayBuffer): Float32Array {
  const view = new DataView(pcm16);
  const float32 = new Float32Array(pcm16.byteLength / 2);
  for (let i = 0; i < float32.length; i++) {
    const int16 = view.getInt16(i * 2, true);
    float32[i] = int16 / 0x8000;
  }
  return float32;
}

/**
 * Audio Worklet processor source that captures mic audio, resamples from the
 * browser's native sample rate down to the target rate (24 kHz), and sends
 * frames to the main thread.
 *
 * The target sample rate is passed via processorOptions.targetSampleRate.
 */
export const CAPTURE_WORKLET_SOURCE = `
class CaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.targetRate = (options.processorOptions && options.processorOptions.targetSampleRate) || 24000;
    this.nativeRate = sampleRate; // global in AudioWorkletGlobalScope
    this.resample = this.nativeRate !== this.targetRate;
    this.ratio = this.resample ? this.nativeRate / this.targetRate : 1;
    this.fractionalIndex = 0;
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) return true;
    const src = input[0];

    if (!this.resample) {
      this.port.postMessage({ audio: src.slice() });
      return true;
    }

    // Linear-interpolation resampling (e.g. 48 kHz -> 24 kHz)
    const outLen = Math.floor(src.length / this.ratio);
    const out = new Float32Array(outLen);
    let idx = this.fractionalIndex;
    for (let i = 0; i < outLen; i++) {
      const floor = Math.floor(idx);
      const frac = idx - floor;
      const a = floor < src.length ? src[floor] : 0;
      const b = floor + 1 < src.length ? src[floor + 1] : a;
      out[i] = a + frac * (b - a);
      idx += this.ratio;
    }
    // Keep fractional remainder for seamless next block
    this.fractionalIndex = idx - src.length;
    if (this.fractionalIndex < 0) this.fractionalIndex = 0;

    this.port.postMessage({ audio: out });
    return true;
  }
}
registerProcessor('capture-processor', CaptureProcessor);
`;

/**
 * Audio Worklet processor for playback — receives chunks and plays them.
 */
export const PLAYBACK_WORKLET_SOURCE = `
class PlaybackProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = [];
    this.port.onmessage = (e) => {
      if (e.data.audio) {
        this.buffer.push(...e.data.audio);
      } else if (e.data.clear) {
        this.buffer = [];
      }
    };
  }

  process(inputs, outputs, parameters) {
    const output = outputs[0][0];
    if (output) {
      for (let i = 0; i < output.length; i++) {
        output[i] = this.buffer.length > 0 ? this.buffer.shift() : 0;
      }
    }
    return true;
  }
}
registerProcessor('playback-processor', PlaybackProcessor);
`;
