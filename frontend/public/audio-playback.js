/**
 * Playback AudioWorklet — from Google's official adk-samples/bidi-demo.
 * Ring buffer receives Int16 PCM at 24kHz, converts to Float32, outputs.
 * AudioContext MUST be created at sampleRate: 24000.
 *
 * It also reports its own position so captions can follow the voice. `played`
 * is the number of samples actually pushed to the speakers — it does NOT
 * advance on underrun, when the buffer starves and the last sample repeats —
 * and `written` is everything enqueued so far. Both are in the same units the
 * server stamps transcript deltas with (samples of PCM in the stream), so the
 * caption highlight lands on the word being spoken and freezes with it on
 * pause. Nothing has to listen: with no port handler this is inert.
 */
const CLOCK_EVERY_BLOCKS = 8; // ~42 ms at 24 kHz / 128-frame quanta

class PCMPlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.bufferSize = 24000 * 180; // 180 seconds at 24kHz
    this.buffer = new Float32Array(this.bufferSize);
    this.writeIndex = 0;
    this.readIndex = 0;
    this.played = 0;
    this.written = 0;
    this.blocks = 0;

    this.port.onmessage = (event) => {
      if (event.data.command === "endOfAudio") {
        this.readIndex = this.writeIndex;
        // The dropped audio is never heard, but it was streamed — count it as
        // played so the caption clock stays level with the server's stamps.
        this.played = this.written;
        this._postClock();
        return;
      }
      const int16Samples = new Int16Array(event.data);
      this._enqueue(int16Samples);
    };
  }

  _postClock() {
    this.port.postMessage({ type: "clock", played: this.played, written: this.written });
  }

  _enqueue(int16Samples) {
    for (let i = 0; i < int16Samples.length; i++) {
      this.buffer[this.writeIndex] = int16Samples[i] / 32768;
      this.writeIndex = (this.writeIndex + 1) % this.bufferSize;
      if (this.writeIndex === this.readIndex) {
        this.readIndex = (this.readIndex + 1) % this.bufferSize;
        // Overwritten before it could be heard — but it WAS streamed, so count
        // it played, the same as the dropped audio in endOfAudio. Without this
        // `played` never catches `written` again and everything waiting on the
        // clock (captions, the gated board events) stalls for good.
        this.played++;
      }
    }
    this.written += int16Samples.length;
  }

  process(inputs, outputs, parameters) {
    const output = outputs[0];
    const framesPerBlock = output[0].length;
    for (let frame = 0; frame < framesPerBlock; frame++) {
      output[0][frame] = this.buffer[this.readIndex];
      if (output.length > 1) {
        output[1][frame] = this.buffer[this.readIndex];
      }
      if (this.readIndex !== this.writeIndex) {
        this.readIndex = (this.readIndex + 1) % this.bufferSize;
        this.played++;
      }
    }
    if (++this.blocks >= CLOCK_EVERY_BLOCKS) {
      this.blocks = 0;
      this._postClock();
    }
    return true;
  }
}
registerProcessor("pcm-player-processor", PCMPlayerProcessor);
