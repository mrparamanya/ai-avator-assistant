class PcmRecorderProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.isRecording = true;
    this.frameCount = 0;
    this.port.onmessage = (event) => {
      if (event.data?.type === "stop") {
        this.isRecording = false;
      }
    };
  }

  process(inputs) {
    if (!this.isRecording) {
      return false;
    }

    const input = inputs[0];
    const channel = input?.[0];
    if (channel) {
      const chunk = new Float32Array(channel);
      this.port.postMessage({ type: "audio", samples: chunk });

      this.frameCount += 1;
      if (this.frameCount % 4 === 0) {
        let sum = 0;
        for (let index = 0; index < channel.length; index += 1) {
          sum += channel[index] * channel[index];
        }
        this.port.postMessage({ type: "level", rms: Math.sqrt(sum / channel.length) });
      }
    }

    return true;
  }
}

registerProcessor("pcm-recorder", PcmRecorderProcessor);
