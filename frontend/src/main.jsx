import React from "react";
import ReactDOM from "react-dom/client";
import { Mic, MicOff, PhoneCall, PhoneOff, Radio, Square, Volume2 } from "lucide-react";
import "./styles.css";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api";
const API_LABEL =
  import.meta.env.VITE_API_BASE_URL || `${window.location.origin}/api (proxied to :8000 in dev)`;

const STATUS_LABELS = {
  idle: "Idle",
  connecting: "Connecting",
  listening: "Listening",
  processing: "Processing",
  speaking: "Speaking",
  error: "Error",
};

const VAD_CONFIG = {
  speechThreshold: 0.018,
  silenceThreshold: 0.012,
  minSpeechMs: 220,
  silenceMs: 700,
  minPeakLevel: 0.02,
};

function generateSessionId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  // Fallback for insecure contexts (like HTTP over local network IP)
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function App() {
  const [status, setStatus] = React.useState("idle");
  const [sessionId] = React.useState(() => generateSessionId());
  const [mediaStream, setMediaStream] = React.useState(null);
  const [lastResponse, setLastResponse] = React.useState(null);
  const [error, setError] = React.useState("");
  const [activeApiBaseUrl] = React.useState(API_LABEL);
  const audioRef = React.useRef(null);
  const audioContextRef = React.useRef(null);
  const monitorContextRef = React.useRef(null);
  const monitorFrameRef = React.useRef(0);
  const monitorSpeakingSinceRef = React.useRef(0);
  const recorderNodeRef = React.useRef(null);
  const sourceRef = React.useRef(null);
  const silenceGainRef = React.useRef(null);
  const recordedBuffersRef = React.useRef([]);
  const sampleRateRef = React.useRef(44100);
  const speechStartedAtRef = React.useRef(0);
  const lastSpeechAtRef = React.useRef(0);
  const peakLevelRef = React.useRef(0);
  const requestControllerRef = React.useRef(null);
  const statusRef = React.useRef(status);

  React.useEffect(() => {
    statusRef.current = status;
  }, [status]);

  React.useEffect(() => {
    return () => {
      stopVadMonitor();
      cleanupRecorder();
      requestControllerRef.current?.abort();
      mediaStream?.getTracks().forEach((track) => track.stop());
    };
  }, [mediaStream]);

  const isRecording = status === "listening";

  async function connectMicrophone() {
    setError("");
    setStatus("connecting");
    try {
      const stream = await getVoiceStream();
      setMediaStream(stream);
      startVadMonitor(stream);
      setStatus("idle");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Microphone permission failed");
      setStatus("error");
    }
  }

  async function startRecording() {
    if (statusRef.current === "listening" || statusRef.current === "processing") {
      return;
    }

    const stream = mediaStream || (await getVoiceStream());
    setMediaStream(stream);
    startVadMonitor(stream);
    recordedBuffersRef.current = [];
    speechStartedAtRef.current = 0;
    lastSpeechAtRef.current = 0;
    peakLevelRef.current = 0;

    const audioContext = new AudioContext();
    await audioContext.audioWorklet.addModule("/pcm-recorder-worklet.js");

    const source = audioContext.createMediaStreamSource(stream);
    const recorderNode = new AudioWorkletNode(audioContext, "pcm-recorder");
    const silenceGain = audioContext.createGain();

    sampleRateRef.current = audioContext.sampleRate;
    silenceGain.gain.value = 0;
    recorderNode.port.onmessage = (event) => {
      if (event.data?.type === "audio") {
        recordedBuffersRef.current.push(event.data.samples);
      }
      if (event.data?.type === "level") {
        handleRecordingLevel(event.data.rms);
      }
    };

    source.connect(recorderNode);
    recorderNode.connect(silenceGain);
    silenceGain.connect(audioContext.destination);
    audioContextRef.current = audioContext;
    sourceRef.current = source;
    recorderNodeRef.current = recorderNode;
    silenceGainRef.current = silenceGain;
    setStatus("listening");
  }

  function stopRecording() {
    if (statusRef.current !== "listening") {
      return;
    }
    cleanupRecorder();
    submitRecording();
  }

  function cleanupRecorder() {
    recorderNodeRef.current?.port.postMessage({ type: "stop" });
    recorderNodeRef.current?.disconnect();
    sourceRef.current?.disconnect();
    silenceGainRef.current?.disconnect();
    void audioContextRef.current?.close();
    recorderNodeRef.current = null;
    sourceRef.current = null;
    silenceGainRef.current = null;
    audioContextRef.current = null;
  }

  function handleRecordingLevel(rms) {
    const now = performance.now();
    peakLevelRef.current = Math.max(peakLevelRef.current, rms);
    if (rms >= VAD_CONFIG.speechThreshold) {
      speechStartedAtRef.current ||= now;
      lastSpeechAtRef.current = now;
      return;
    }

    const speechDuration = speechStartedAtRef.current ? now - speechStartedAtRef.current : 0;
    const silenceDuration = lastSpeechAtRef.current ? now - lastSpeechAtRef.current : 0;
    if (
      statusRef.current === "listening" &&
      rms <= VAD_CONFIG.silenceThreshold &&
      speechDuration >= VAD_CONFIG.minSpeechMs &&
      silenceDuration >= VAD_CONFIG.silenceMs
    ) {
      if (peakLevelRef.current < VAD_CONFIG.minPeakLevel) {
        cleanupRecorder();
        setStatus("idle");
        return;
      }
      stopRecording();
    }
  }

  function startVadMonitor(stream) {
    if (monitorContextRef.current) {
      return;
    }

    const monitorContext = new AudioContext();
    const analyser = monitorContext.createAnalyser();
    const source = monitorContext.createMediaStreamSource(stream);
    const silenceGain = monitorContext.createGain();
    const samples = new Float32Array(analyser.fftSize);
    silenceGain.gain.value = 0;
    source.connect(analyser);
    analyser.connect(silenceGain);
    silenceGain.connect(monitorContext.destination);
    monitorContextRef.current = monitorContext;

    const tick = () => {
      if (monitorContext.state === "suspended") {
        void monitorContext.resume();
      }
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (let index = 0; index < samples.length; index += 1) {
        const sample = samples[index];
        sum += sample * sample;
      }
      const rms = Math.sqrt(sum / samples.length);
      const now = performance.now();

      if (statusRef.current === "speaking" && rms >= VAD_CONFIG.speechThreshold) {
        monitorSpeakingSinceRef.current ||= now;
        if (now - monitorSpeakingSinceRef.current >= 180) {
          interruptPlayback({ restartListening: true });
          return;
        }
      } else {
        monitorSpeakingSinceRef.current = 0;
      }

      monitorFrameRef.current = requestAnimationFrame(tick);
    };
    monitorFrameRef.current = requestAnimationFrame(tick);
  }

  function stopVadMonitor() {
    if (monitorFrameRef.current) {
      cancelAnimationFrame(monitorFrameRef.current);
      monitorFrameRef.current = 0;
    }
    void monitorContextRef.current?.close();
    monitorContextRef.current = null;
    monitorSpeakingSinceRef.current = 0;
  }

  async function interruptSession() {
    try {
      await fetch(`${API_BASE_URL}/sessions/${sessionId}/interrupt`, { method: "POST" });
    } catch {
      // Local interruption should still happen if the backend turn has already finished.
    }
  }

  async function submitRecording() {
    setStatus("processing");
    setError("");

    const blob = encodeWav(recordedBuffersRef.current, sampleRateRef.current);
    if (blob.size <= 44) {
      setStatus("idle");
      return;
    }

    const formData = new FormData();
    formData.append("audio", blob, "voice.wav");
    formData.append("session_id", sessionId);

    try {
      requestControllerRef.current = new AbortController();
      const response = await postVoiceRequest(formData, requestControllerRef.current.signal);
      const payload = await response.json();
      if (payload.interrupted) {
        setStatus("idle");
        return;
      }
      setLastResponse(payload);
      setStatus("speaking");

      if (audioRef.current) {
        audioRef.current.src = resolveAudioUrl(payload.audio_url);
        await audioRef.current.play();
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setStatus("idle");
        return;
      }
      setError(err instanceof Error ? err.message : "Request failed");
      setStatus("error");
    } finally {
      requestControllerRef.current = null;
    }
  }

  async function interruptPlayback(options = {}) {
    requestControllerRef.current?.abort();
    void interruptSession();
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    cleanupRecorder();
    setStatus("idle");
    if (options.restartListening && mediaStream) {
      setTimeout(() => {
        startRecording().catch((err) => {
          setError(err instanceof Error ? err.message : "Could not restart listening");
          setStatus("error");
        });
      }, 120);
    }
  }

  function disconnect() {
    mediaStream?.getTracks().forEach((track) => track.stop());
    interruptPlayback();
    stopVadMonitor();
    setMediaStream(null);
  }

  return (
    <main className="app-shell">
      <section className="workspace">
        <div className="avatar-stage" aria-label="Avatar preview">
          <div className={`avatar-core avatar-core--${status}`}>
            <div className="avatar-face">
              <span className="avatar-eye" />
              <span className="avatar-eye" />
              <span className="avatar-mouth" />
            </div>
          </div>
          <div className="signal-bars" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </div>
        </div>

        <aside className="control-panel">
          <div className="session-header">
            <div>
              <p className="eyebrow">AI Avatar Assistant</p>
              <h1>Voice Console</h1>
            </div>
            <StatusBadge status={status} />
          </div>

          <div className="button-row">
            <button type="button" className="icon-button" onClick={connectMicrophone} title="Connect microphone">
              <PhoneCall size={20} />
            </button>
            <button
              type="button"
              className="primary-button"
              onClick={() => {
                if (status === "speaking") {
                  interruptPlayback({ restartListening: true });
                  return;
                }
                if (isRecording) {
                  stopRecording();
                  return;
                }
                startRecording().catch((err) => {
                  setError(err instanceof Error ? err.message : "Could not start recording");
                  setStatus("error");
                });
              }}
              disabled={status === "connecting" || status === "processing"}
            >
              {isRecording ? <Square size={18} /> : <Mic size={18} />}
              {isRecording ? "Stop" : "Speak"}
            </button>
            <button type="button" className="icon-button" onClick={() => interruptPlayback()} title="Interrupt playback">
              <MicOff size={20} />
            </button>
            <button type="button" className="icon-button" onClick={disconnect} title="Disconnect">
              <PhoneOff size={20} />
            </button>
          </div>

          <div className="state-grid">
            <Metric icon={<Radio size={17} />} label="Session" value={sessionId.slice(0, 8)} />
            <Metric icon={<Volume2 size={17} />} label="Voice" value={lastResponse?.selected_voice || "Auto"} />
          </div>

          <div className="api-line">
            <span>API</span>
            <code>{activeApiBaseUrl}</code>
          </div>

          <div className="transcript-panel">
            <p className="label">Transcript</p>
            <p>{lastResponse?.transcript || "Your next recorded message will appear here."}</p>
          </div>

          <div className="transcript-panel">
            <p className="label">Assistant</p>
            <p>{lastResponse?.response_text || "The spoken assistant reply will appear here."}</p>
          </div>

          {error ? <p className="error-text">{error}</p> : null}
        </aside>
      </section>
      <audio
        ref={audioRef}
        onEnded={() => {
          setStatus("idle");
          if (mediaStream) {
            startRecording().catch((err) => {
              setError(err instanceof Error ? err.message : "Could not continue listening");
              setStatus("error");
            });
          }
        }}
      />
    </main>
  );
}

async function getVoiceStream() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("Microphone access is blocked. Please use HTTPS, localhost, or enable insecure origins in browser settings.");
  }
  return navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });
}

async function postVoiceRequest(formData, signal) {
  const response = await fetch(`${API_BASE_URL}/voice/respond`, {
    method: "POST",
    body: formData,
    signal,
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `Voice pipeline failed with HTTP ${response.status}`);
  }

  return response;
}

function resolveAudioUrl(audioPath) {
  if (/^https?:\/\//.test(audioPath)) {
    return audioPath;
  }
  if (import.meta.env.VITE_API_BASE_URL) {
    const base = import.meta.env.VITE_API_BASE_URL.replace(/\/$/, "");
    return `${base}${audioPath}`;
  }
  // Always return the relative path so Vite's proxy can route it to backend
  return audioPath;
}

function encodeWav(buffers, sampleRate) {
  const samples = flattenBuffers(buffers);
  const dataLength = samples.length * 2;
  const buffer = new ArrayBuffer(44 + dataLength);
  const view = new DataView(buffer);

  writeString(view, 0, "RIFF");
  view.setUint32(4, 36 + dataLength, true);
  writeString(view, 8, "WAVE");
  writeString(view, 12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(view, 36, "data");
  view.setUint32(40, dataLength, true);

  let offset = 44;
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]));
    view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    offset += 2;
  }

  return new Blob([view], { type: "audio/wav" });
}

function flattenBuffers(buffers) {
  const length = buffers.reduce((total, buffer) => total + buffer.length, 0);
  const result = new Float32Array(length);
  let offset = 0;
  for (const buffer of buffers) {
    result.set(buffer, offset);
    offset += buffer.length;
  }
  return result;
}

function writeString(view, offset, value) {
  for (let index = 0; index < value.length; index += 1) {
    view.setUint8(offset + index, value.charCodeAt(index));
  }
}

function StatusBadge({ status }) {
  return <span className={`status-badge status-badge--${status}`}>{STATUS_LABELS[status]}</span>;
}

function Metric({ icon, label, value }) {
  return (
    <div className="metric">
      {icon}
      <div>
        <p className="label">{label}</p>
        <strong>{value}</strong>
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
