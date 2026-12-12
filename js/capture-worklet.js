// capture-worklet.js：マイクの PCM を受け取り、まとめてメインのスレッドへ送る（AudioWorklet の中で動く）。
// 1回に届くのは128サンプルなので、BLOCK サンプルずつまとめて送る（メッセージの数を減らすため）。
const BLOCK = 2048;

class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buf = new Float32Array(BLOCK);
    this.pos = 0;
    this.alive = true;
    this.port.onmessage = (e) => { if (e.data === 'stop') this.alive = false; };
  }

  process(inputs) {
    const input = inputs[0];
    if (input && input.length) {
      const a = input[0], b = input.length > 1 ? input[1] : null;  // 2チャンネルで届いたときは平均してモノラルに
      for (let i = 0; i < a.length; i++) {
        this.buf[this.pos++] = b ? (a[i] + b[i]) * 0.5 : a[i];
        if (this.pos === BLOCK) {
          this.port.postMessage(this.buf, [this.buf.buffer]);
          this.buf = new Float32Array(BLOCK);
          this.pos = 0;
        }
      }
    }
    return this.alive;
  }
}

registerProcessor('brd-capture', CaptureProcessor);
