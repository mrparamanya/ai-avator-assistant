import React from "react";
import ReactDOM from "react-dom/client";
import { Mic, MicOff, PhoneCall, PhoneOff, Radio, Square, Volume2 } from "lucide-react";
import { ConnectionState, Room, RoomEvent, Track, LocalAudioTrack } from "livekit-client";
import "./styles.css";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api";
const API_LABEL =
  import.meta.env.VITE_API_BASE_URL || `${window.location.origin}/api (proxied to :8000 in dev)`;
const HTTP_FALLBACK_ENABLED = import.meta.env.VITE_HTTP_FALLBACK_ENABLED === "true";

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

const DIRECT_CAPTURE_MAX_MS = 12000;

function logAppEvent(level, message, details = {}) {
  const payload = Object.keys(details).length ? details : undefined;
  const prefix = "[AI Avatar]";
  if (level === "warn") {
    console.warn(prefix, message, payload || "");
    return;
  }
  if (level === "error") {
    console.error(prefix, message, payload || "");
    return;
  }
  console.info(prefix, message, payload || "");
}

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
  const [livekitConnected, setLivekitConnected] = React.useState(false);
  const [livekitRoomName, setLivekitRoomName] = React.useState("");
  const [livekitIdentity, setLivekitIdentity] = React.useState("");
  const [selectedMode, setSelectedMode] = React.useState("livekit");
  const [httpFallbackEnabled, setHttpFallbackEnabled] = React.useState(HTTP_FALLBACK_ENABLED);
  const [modeSyncPending, setModeSyncPending] = React.useState(false);
  const [lastResponse, setLastResponse] = React.useState(null);
  const [error, setError] = React.useState("");
  const [captureMode, setCaptureMode] = React.useState("vad");
  const [activeApiBaseUrl] = React.useState(API_LABEL);
  const isHttpMode = selectedMode === "http";
  const connectionModeLabel = livekitConnected
    ? "LiveKit room"
    : isHttpMode
      ? "HTTP fallback"
      : "Room only";
  const audioRef = React.useRef(null);
  const roomRef = React.useRef(null);
  const remoteAudioTrackRef = React.useRef(null);
  const livekitLocalTrackRef = React.useRef(null);
  const audioContextRef = React.useRef(null);
  const monitorContextRef = React.useRef(null);
  const debugAudioContextRef = React.useRef(null);
  const debugTimeoutRef = React.useRef(null);
  const monitorFrameRef = React.useRef(0);
  const monitorSpeakingSinceRef = React.useRef(0);
  const monitorLogRef = React.useRef(0);
  const monitorLabelRef = React.useRef("");
  const monitorSilentSinceRef = React.useRef(0);
  const recorderNodeRef = React.useRef(null);
  const sourceRef = React.useRef(null);
  const silenceGainRef = React.useRef(null);
  const directCaptureTimerRef = React.useRef(0);
  const recordedBuffersRef = React.useRef([]);
  const sampleRateRef = React.useRef(44100);
  const speechStartedAtRef = React.useRef(0);
  const lastSpeechAtRef = React.useRef(0);
  const peakLevelRef = React.useRef(0);
  const requestControllerRef = React.useRef(null);
  const statusRef = React.useRef(status);

  function unlockAudio() {
    if (!audioRef.current) {
      return;
    }
    audioRef.current.muted = true;
    const playAttempt = audioRef.current.play();
    if (playAttempt?.catch) {
      playAttempt.catch(() => {});
    }
    setTimeout(() => {
      if (audioRef.current) {
        audioRef.current.muted = false;
      }
    }, 0);
  }

  // Debug function to test raw stream audio level (bypasses LiveKit)
  function testStreamAudioLevel(stream) {
    // Wait a moment for mic to stabilize
    debugTimeoutRef.current = setTimeout(() => {
      const ctx = new AudioContext();
      debugAudioContextRef.current = ctx;
      const analyser = ctx.createAnalyser();
      const source = ctx.createMediaStreamSource(stream);
      source.connect(analyser);
      analyser.fftSize = 256;
      const data = new Float32Array(analyser.frequencyBinCount);

      const check = () => {
        if (stream.active) {
          analyser.getFloatTimeDomainData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
          const rms = Math.sqrt(sum / data.length);
          logAppEvent("info", "Raw stream test RMS (delayed)", { rms: Number(rms.toFixed(4)) });
          requestAnimationFrame(check);
        } else {
          ctx.close();
          debugAudioContextRef.current = null;
        }
      };
      check();
    }, 500); // Wait 500ms for mic to stabilize
  }

  React.useEffect(() => {
    statusRef.current = status;
  }, [status]);

  // Clean up stream resources when mediaState changes — never destroy LiveKit connection here
  React.useEffect(() => {
    return () => {
      if (!mediaStream) return;
      stopVadMonitor();
      cleanupRecorder();
      cleanupDirectRecorder();
      requestControllerRef.current?.abort();
      clearTimeout(debugTimeoutRef.current);
      void debugAudioContextRef.current?.close();
      debugAudioContextRef.current = null;
      mediaStream.getTracks().forEach((track) => track.stop());
    };
  }, [mediaStream]);

  // Clean up LiveKit only on unmount
  React.useEffect(() => {
    return () => {
      disconnectLiveKitRoom();
    };
  }, []);

  const isRecording = status === "listening" && !livekitConnected && isHttpMode;

  function getLocalMicTrack() {
    const refTrack = livekitLocalTrackRef.current;
    const fromRef = refTrack?.mediaStreamTrack;
    const fromStream = mediaStream?.getAudioTracks?.()[0] ?? null;
    if (!fromRef && !fromStream) {
      logAppEvent("warn", "getLocalMicTrack: no track found", {
        refIsNull: refTrack === null,
        refIsLocalAudioTrack: refTrack?.constructor?.name === "LocalAudioTrack",
        mediaStreamReady: Boolean(mediaStream),
        mediaStreamId: mediaStream?.id ?? null,
      });
    }
    return fromRef || fromStream || null;
  }

  function clearRemoteAudioElement() {
    if (!audioRef.current) {
      return;
    }
    if (remoteAudioTrackRef.current) {
      remoteAudioTrackRef.current.detach(audioRef.current);
      remoteAudioTrackRef.current = null;
    }
    audioRef.current.pause();
    audioRef.current.srcObject = null;
    audioRef.current.removeAttribute("src");
    audioRef.current.load();
  }

  function isRemoteAudioPlaying() {
    return Boolean(
      livekitConnected &&
      remoteAudioTrackRef.current &&
      audioRef.current &&
      !audioRef.current.paused &&
      !audioRef.current.ended,
    );
  }

  function attachRemoteAudioTrack(track, participant) {
    if (!audioRef.current || track.kind !== "audio") {
      return;
    }
    if (remoteAudioTrackRef.current) {
      remoteAudioTrackRef.current.detach(audioRef.current);
    }
    remoteAudioTrackRef.current = track;
    audioRef.current.muted = false;
    audioRef.current.volume = 1;
    track.attach(audioRef.current);
    const playAttempt = audioRef.current.play();
    if (playAttempt?.catch) {
      playAttempt.catch((err) => {
        logAppEvent("warn", "Remote audio autoplay failed", {
          participant: participant?.identity,
          reason: err instanceof Error ? err.message : String(err),
        });
      });
    }
    logAppEvent("info", "Attached remote audio track", {
      participant: participant?.identity,
      trackSid: track.sid,
    });
  }

  function ensureRemoteAudioSubscription(publication, participant) {
    if (!publication || participant?.isLocal) {
      return;
    }
    if (publication.kind !== "audio") {
      return;
    }

    logAppEvent("info", "Remote audio publication discovered", {
      participant: participant?.identity,
      trackName: publication.trackName,
      trackSid: publication.trackSid,
      isSubscribed: publication.isSubscribed,
      isMuted: publication.isMuted,
    });

    if (publication.track) {
      attachRemoteAudioTrack(publication.track, participant);
      return;
    }

    if (!publication.isSubscribed && typeof publication.setSubscribed === "function") {
      publication.setSubscribed(true);
      logAppEvent("info", "Requested subscription for remote audio publication", {
        participant: participant?.identity,
        trackSid: publication.trackSid,
      });
    }
  }

  function cleanupDirectRecorder() {
    if (directCaptureTimerRef.current) {
      window.clearTimeout(directCaptureTimerRef.current);
      directCaptureTimerRef.current = 0;
    }
  }

  function disconnectLiveKitRoom(options = {}) {
    const localTrack = livekitLocalTrackRef.current;
    if (localTrack) {
      roomRef.current?.localParticipant?.unpublishTrack(localTrack);
      localTrack.stop();
      livekitLocalTrackRef.current = null;
    }
    if (roomRef.current) {
      if (!options.skipDisconnect) {
        roomRef.current.disconnect();
      }
      roomRef.current = null;
    }
    if (!options.silent) {
      logAppEvent("info", httpFallbackEnabled ? "Connection mode reset to HTTP fallback" : "Connection mode reset to room-only", {
        sessionId,
      });
    }
    setLivekitConnected(false);
    setLivekitRoomName("");
    setLivekitIdentity("");
    clearRemoteAudioElement();
  }

  async function connectMicrophone() {
    setError("");
    setStatus("connecting");
    try {
      unlockAudio();
      // Get microphone access using the same function as HTTP mode
      const stream = await getVoiceStream();

      const audioTrack = stream.getAudioTracks()[0];
      logAppEvent("info", "Got microphone track", {
        enabled: audioTrack.enabled,
        readyState: audioTrack.readyState,
        label: audioTrack.label,
        id: audioTrack.id,
      });

      // Create LocalAudioTrack directly from the MediaStreamTrack
      const localTrack = new LocalAudioTrack(audioTrack, {
        name: "browser-mic",
      });
      localTrack.mediaStream = stream; // Associate with original getUserMedia stream
      livekitLocalTrackRef.current = localTrack;
      setMediaStream(stream);

      // Ensure the track is enabled before publishing
      if (import.meta.env.DEV) {
        if (audioTrack.enabled) {
          logAppEvent("info", "Microphone track is enabled");
        } else {
          logAppEvent("warn", "Microphone track is disabled, enabling...");
        }
      }
      if (!audioTrack.enabled) {
        audioTrack.enabled = true;
      }

      // Log LocalAudioTrack details (DEV-only)
      if (import.meta.env.DEV) {
        logAppEvent("info", "LocalAudioTrack details", {
          trackId: localTrack.mediaStreamTrack?.id,
          enabled: localTrack.mediaStreamTrack?.enabled,
          readyState: localTrack.mediaStreamTrack?.readyState,
          hasMediaStream: Boolean(localTrack.mediaStream),
        });
      }

      // VAD monitor consumes stream audio via Web Audio API
      startVadMonitor(stream, { logLabel: "livekit" }, audioTrack);

      const tokenResponse = await fetch(`${API_BASE_URL}/livekit/token`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          room_name: sessionId,
          identity: `user-${sessionId.slice(0, 8)}`,
          display_name: "Browser User",
        }),
      });

      if (!tokenResponse.ok) {
        const payload = await tokenResponse.json().catch(() => ({}));
        throw new Error(payload.detail || `LiveKit token request failed with HTTP ${tokenResponse.status}`);
      }

      const tokenPayload = await tokenResponse.json();
      const room = new Room({ adaptiveStream: true, dynacast: true });

      room.on(RoomEvent.ConnectionStateChanged, (state) => {
        if (state === ConnectionState.Reconnecting) {
          setStatus("connecting");
          return;
        }
        if (state === ConnectionState.Connected) {
          setStatus("listening");
          return;
        }
        if (state === ConnectionState.Disconnected) {
          if (statusRef.current !== "error") {
            setStatus("idle");
          }
        }
      });

      room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
        logAppEvent("info", `Track subscribed - kind: ${track.kind}, participant: ${participant?.identity}, isLocal: ${participant?.isLocal}`);

        if (track.kind !== "audio" || !audioRef.current) {
          return;
        }

        if (participant?.isLocal) {
          logAppEvent("info", "Skipping local participant audio track");
          return;
        }
        attachRemoteAudioTrack(track, participant);
        setStatus(getLocalMicTrack()?.enabled === false ? "idle" : "listening");
      });

      room.on(RoomEvent.TrackPublished, (publication, participant) => {
        logAppEvent("info", "Track published event received", {
          participant: participant?.identity,
          isLocal: participant?.isLocal,
          kind: publication?.kind,
          trackName: publication?.trackName,
          trackSid: publication?.trackSid,
        });
        ensureRemoteAudioSubscription(publication, participant);
      });

      room.on(RoomEvent.ParticipantConnected, (participant) => {
        logAppEvent("info", "Remote participant connected", {
          participant: participant?.identity,
          trackCount: participant?.trackPublications?.size || 0,
        });
        participant.trackPublications.forEach((publication) => {
          ensureRemoteAudioSubscription(publication, participant);
        });
      });

      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        if (track.kind === "audio") {
          clearRemoteAudioElement();
          setStatus(getLocalMicTrack()?.enabled === false ? "idle" : "listening");
        }
      });

      room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
        const remoteParticipantSpeaking = speakers.some((participant) => !participant?.isLocal);
        if (remoteParticipantSpeaking) {
          setStatus("speaking");
          return;
        }
        if (isRemoteAudioPlaying()) {
          setStatus("speaking");
          return;
        }
        setStatus(getLocalMicTrack()?.enabled === false ? "idle" : "listening");
      });

      room.on(RoomEvent.Disconnected, () => {
        disconnectLiveKitRoom({ skipDisconnect: true });
        if (statusRef.current !== "error") {
          setStatus("idle");
        }
      });

      await room.connect(tokenPayload.url, tokenPayload.token, { autoSubscribe: true });
      await room.localParticipant.publishTrack(localTrack, {
        name: "browser-mic",
        source: Track.Source.Microphone,
      });
      room.remoteParticipants.forEach((participant) => {
        participant.trackPublications.forEach((publication) => {
          ensureRemoteAudioSubscription(publication, participant);
        });
      });
      if (import.meta.env.DEV) {
        logAppEvent("info", "Published local microphone track", {
          sessionId,
          source: String(localTrack.source),
          trackId: localTrack.mediaStreamTrack?.id,
          trackEnabled: localTrack.mediaStreamTrack?.enabled,
        });

        setTimeout(() => {
          const track = livekitLocalTrackRef.current;
          if (track) {
            logAppEvent("info", "Post-publish track status", {
              enabled: track.mediaStreamTrack?.enabled,
              readyState: track.mediaStreamTrack?.readyState,
            });
          }
        }, 2000);
      }

      roomRef.current = room;
      setLivekitConnected(true);
      setSelectedMode("livekit");
      setLivekitRoomName(tokenPayload.room_name || sessionId);
      setLivekitIdentity(tokenPayload.identity || `user-${sessionId.slice(0, 8)}`);
      logAppEvent("info", "LiveKit room connected", {
        roomName: tokenPayload.room_name || sessionId,
        identity: tokenPayload.identity || `user-${sessionId.slice(0, 8)}`,
        url: tokenPayload.url,
      });
      setLastResponse({
        transcript: "",
        response_text: "LiveKit room connected. Speak naturally to stream audio.",
        audio_url: "",
        detected_language: "livekit",
        selected_voice: "LiveKit",
        session_id: sessionId,
        turn_id: 0,
        interrupted: false,
      });
      setStatus("listening");
    } catch (err) {
      stopVadMonitor();
      cleanupRecorder();
      mediaStream?.getTracks().forEach((track) => track.stop());
      void debugAudioContextRef.current?.close();
      debugAudioContextRef.current = null;
      disconnectLiveKitRoom({ skipDisconnect: true });
      setMediaStream(null);
      logAppEvent("warn", "LiveKit connection failed", {
        sessionId,
        reason: err instanceof Error ? err.message : String(err),
      });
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
    startVadMonitor(stream, { logLabel: "http" });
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

  async function startDirectRecording() {
    if (statusRef.current === "listening" || statusRef.current === "processing") {
      return;
    }

    const stream = mediaStream || (await getVoiceStream());
    setMediaStream(stream);
    cleanupRecorder();
    cleanupDirectRecorder();
    setError("");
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
    };

    source.connect(recorderNode);
    recorderNode.connect(silenceGain);
    silenceGain.connect(audioContext.destination);
    audioContextRef.current = audioContext;
    sourceRef.current = source;
    recorderNodeRef.current = recorderNode;
    silenceGainRef.current = silenceGain;
    setStatus("listening");
    directCaptureTimerRef.current = window.setTimeout(() => {
      void stopDirectRecording();
    }, DIRECT_CAPTURE_MAX_MS);
  }

  async function stopDirectRecording() {
    if (statusRef.current !== "listening" || livekitConnected || !isHttpMode || captureMode !== "direct") {
      return;
    }
    cleanupDirectRecorder();
    cleanupRecorder();
    await submitRecording();
  }

  function stopRecording() {
    if (statusRef.current !== "listening" || livekitConnected || !isHttpMode) {
      return;
    }
    cleanupRecorder();
    submitRecording();
  }

  async function submitDirectRecording(blob) {
    setStatus("processing");
    setError("");

    logAppEvent("info", "Submitting direct voice capture", {
      sessionId,
      size: blob.size,
      type: blob.type,
      endpoint: `${API_BASE_URL}/voice/respond`,
    });

    const audioBlob = blob.type.startsWith("audio/wav") ? blob : blob;
    const formData = new FormData();
    formData.append("audio", audioBlob, blob.type.includes("webm") ? "voice.webm" : "voice.wav");
    formData.append("session_id", sessionId);

    try {
      requestControllerRef.current = new AbortController();
      const response = await postVoiceRequest(formData, requestControllerRef.current.signal);
      const payload = await response.json();
      setLastResponse(payload);
      if (payload.interrupted) {
        setStatus("idle");
        return;
      }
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

  function startVadMonitor(stream, options = {}, micTrack = null) {
    // Always clean up existing monitor to avoid stale state
    if (monitorContextRef.current) {
      logAppEvent("info", "Cleaning up existing VAD monitor before starting new one");
      stopVadMonitor();
    }

    monitorLabelRef.current = options.logLabel || "";
    monitorLogRef.current = 0;
    logAppEvent("info", "Mic monitor started", { label: monitorLabelRef.current, streamId: stream.id });

    const monitorContext = new AudioContext();
    logAppEvent("info", "VAD AudioContext created", { state: monitorContext.state });

    // Ensure AudioContext is running
    if (monitorContext.state === "suspended") {
      monitorContext.resume().then(() => {
        logAppEvent("info", "VAD AudioContext resumed");
      });
    }

    const analyser = monitorContext.createAnalyser();
    analyser.fftSize = 2048;

    const source = monitorContext.createMediaStreamSource(stream);
    logAppEvent("info", "VAD source connected", { trackCount: stream.getAudioTracks().length });

    const silenceGain = monitorContext.createGain();
    const samples = new Float32Array(analyser.fftSize);
    silenceGain.gain.value = 0;
    source.connect(analyser);
    analyser.connect(silenceGain);
    silenceGain.connect(monitorContext.destination);
    monitorContextRef.current = monitorContext;

    const tick = () => {
      if (monitorContext.state === "suspended") {
        logAppEvent("warn", "VAD AudioContext is suspended, resuming...");
        void monitorContext.resume();
      }
      // Double-check we can still read from the source
      try {
        analyser.getFloatTimeDomainData(samples);
      } catch (e) {
        logAppEvent("error", "VAD analyser failed to get data", { error: e.message });
        return;
      }
      let sum = 0;
      for (let index = 0; index < samples.length; index += 1) {
        const sample = samples[index];
        sum += sample * sample;
      }
      const rms = Math.sqrt(sum / samples.length);
      const now = performance.now();
      const localTrack = micTrack || getLocalMicTrack();

      if (import.meta.env.DEV) {
        if (monitorLabelRef.current === "livekit" && monitorLogRef.current === 0 && rms > 0) {
          logAppEvent("info", "VAD monitor detecting audio", {
            rms: Number(rms.toFixed(4)),
          });
        }

        if (monitorLabelRef.current && now - monitorLogRef.current >= 1000) {
          logAppEvent("info", "Mic level", {
            label: monitorLabelRef.current,
            rms: Number(rms.toFixed(4)),
            enabled: localTrack?.enabled,
            muted: localTrack?.muted,
            readyState: localTrack?.readyState,
          });
        }
      }

      if (monitorLabelRef.current && now - monitorLogRef.current >= 1000) {
        monitorLogRef.current = now;
        if (!import.meta.env.DEV) {
          logAppEvent("info", "VAD mic level", {
            label: monitorLabelRef.current,
            rms: Number(rms.toFixed(4)),
            enabled: localTrack?.enabled,
            muted: localTrack?.muted,
            readyState: localTrack?.readyState,
          });
        }
      }

      if (monitorLabelRef.current === "livekit" && rms < 0.0005) {
        monitorSilentSinceRef.current ||= now;
        if (now - monitorSilentSinceRef.current >= 5000 && now - monitorLogRef.current < 80) {
          logAppEvent("warn", "Local microphone is publishing silence", {
            enabled: localTrack?.enabled,
            muted: localTrack?.muted,
            readyState: localTrack?.readyState,
          });
        }
      } else {
        monitorSilentSinceRef.current = 0;
      }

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
    monitorLabelRef.current = "";
    monitorLogRef.current = 0;
    monitorSilentSinceRef.current = 0;
  }

  async function interruptSession() {
    if (livekitConnected || !isHttpMode) {
      return;
    }
    try {
      await fetch(`${API_BASE_URL}/sessions/${sessionId}/interrupt`, { method: "POST" });
    } catch {
      // Local interruption should still happen if the backend turn has already finished.
    }
  }

  async function submitRecording() {
    if (!isHttpMode) {
      logAppEvent("warn", "HTTP fallback is disabled; skipping audio upload", { sessionId });
      return;
    }

    setStatus("processing");
    setError("");

    logAppEvent("info", "Submitting audio through HTTP fallback", {
      sessionId,
      endpoint: `${API_BASE_URL}/voice/respond`,
    });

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
      logAppEvent("info", "HTTP fallback response received", {
        sessionId,
        interrupted: Boolean(payload.interrupted),
        selectedVoice: payload.selected_voice,
        detectedLanguage: payload.detected_language,
      });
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
    cleanupDirectRecorder();
    if (!livekitConnected && isHttpMode) {
      void interruptSession();
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (livekitConnected) {
      const localAudioTrack = getLocalMicTrack();
      if (localAudioTrack && options.restartListening) {
        localAudioTrack.enabled = true;
      }
      setStatus(localAudioTrack?.enabled === false ? "idle" : "listening");
      return;
    }

    if (!isHttpMode) {
      setStatus("idle");
      return;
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
    cleanupDirectRecorder();
    disconnectLiveKitRoom();
    void debugAudioContextRef.current?.close();
    debugAudioContextRef.current = null;
    setMediaStream(null);
    setLastResponse(null);
  }

  React.useEffect(() => {
    let mounted = true;

    const hydrateMode = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/sessions/${sessionId}/mode`);
        if (!response.ok) {
          throw new Error(`Mode sync failed with HTTP ${response.status}`);
        }
        const payload = await response.json();
        if (!mounted) {
          return;
        }
        setHttpFallbackEnabled(Boolean(payload.http_fallback_enabled));
        setSelectedMode(payload.mode === "http" ? "http" : "livekit");
      } catch {
        if (!mounted) {
          return;
        }
        setHttpFallbackEnabled(HTTP_FALLBACK_ENABLED);
      }
    };

    void hydrateMode();

    return () => {
      mounted = false;
    };
  }, [sessionId]);

  async function updateSessionMode(mode) {
    if (mode === selectedMode || modeSyncPending) {
      return;
    }

    setError("");
    setModeSyncPending(true);
    try {
      const response = await fetch(`${API_BASE_URL}/sessions/${sessionId}/mode`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ mode }),
      });

      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Mode update failed with HTTP ${response.status}`);
      }

      setHttpFallbackEnabled(Boolean(payload.http_fallback_enabled));
      setSelectedMode(payload.mode === "http" ? "http" : "livekit");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update mode");
    } finally {
      setModeSyncPending(false);
    }
  }

  const connectionDetails = livekitConnected
    ? {
        mode: "LiveKit room",
        agent: `Agent: LiveKit worker (room ${livekitRoomName || sessionId.slice(0, 8)})`,
        path: "Path: Browser mic -> LiveKit -> worker agent -> LiveKit -> audio",
      }
    : {
        mode: isHttpMode ? "HTTP fallback" : "Room only",
        agent: isHttpMode
          ? "Agent: none (backend orchestrator handles STT/LLM/TTS)"
          : "Agent: LiveKit worker (waiting to connect to room)",
        path: isHttpMode
          ? "Path: Browser WAV -> POST /voice/respond -> MP3 playback"
          : "Path: Browser mic -> LiveKit room -> worker agent -> audio",
      };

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

          <div className="mode-switch" role="group" aria-label="Connection mode">
            <button
              type="button"
              className={`mode-switch-button ${selectedMode === "livekit" ? "mode-switch-button--active" : ""}`}
              onClick={() => {
                void updateSessionMode("livekit");
              }}
              disabled={
                status === "connecting" ||
                status === "processing" ||
                livekitConnected ||
                modeSyncPending
              }
            >
              LiveKit room
            </button>
            <button
              type="button"
              className={`mode-switch-button ${selectedMode === "http" ? "mode-switch-button--active" : ""}`}
              onClick={() => {
                void updateSessionMode("http");
              }}
              disabled={
                !httpFallbackEnabled ||
                status === "connecting" ||
                status === "processing" ||
                livekitConnected ||
                modeSyncPending
              }
              title={!httpFallbackEnabled ? "HTTP fallback is disabled by backend configuration" : "HTTP fallback mode"}
            >
              HTTP fallback
            </button>
          </div>

          {isHttpMode ? (
            <div className="mode-switch" role="group" aria-label="Capture mode">
              <button
                type="button"
                className={`mode-switch-button ${captureMode === "vad" ? "mode-switch-button--active" : ""}`}
                onClick={() => setCaptureMode("vad")}
                disabled={status === "connecting" || status === "processing" || livekitConnected}
              >
                VAD capture
              </button>
              <button
                type="button"
                className={`mode-switch-button ${captureMode === "direct" ? "mode-switch-button--active" : ""}`}
                onClick={() => setCaptureMode("direct")}
                disabled={status === "connecting" || status === "processing" || livekitConnected}
              >
                Direct voice fallback
              </button>
            </div>
          ) : null}

          <div className="button-row">
            <button type="button" className="icon-button" onClick={connectMicrophone} title="Connect microphone">
              <PhoneCall size={20} />
            </button>
            <button
              type="button"
              className="primary-button"
              onClick={() => {
                if (livekitConnected) {
                  const localAudioTrack = getLocalMicTrack();
                  if (localAudioTrack?.enabled === false) {
                    localAudioTrack.enabled = true;
                    logAppEvent("info", "Local microphone unmuted", {
                      readyState: localAudioTrack.readyState,
                    });
                    setStatus("listening");
                  }
                  return;
                }
                if (!isHttpMode) {
                  connectMicrophone().catch((err) => {
                    setError(err instanceof Error ? err.message : "Could not connect to LiveKit");
                    setStatus("error");
                  });
                  return;
                }
                if (status === "speaking") {
                  interruptPlayback({ restartListening: true });
                  return;
                }
                if (isHttpMode && captureMode === "direct") {
                  if (statusRef.current === "listening") {
                    stopDirectRecording();
                    return;
                  }
                  startDirectRecording().catch((err) => {
                    setError(err instanceof Error ? err.message : "Could not start direct capture");
                    setStatus("error");
                  });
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
              {livekitConnected ? (getLocalMicTrack()?.enabled === false ? <MicOff size={18} /> : <Mic size={18} />) : isRecording ? <Square size={18} /> : <Mic size={18} />}
              {livekitConnected
                ? (getLocalMicTrack()?.enabled === false ? "Unmute" : "Listening")
                : isHttpMode
                  ? captureMode === "direct"
                    ? (status === "listening" ? "Stop Voice" : "Talk")
                    : (isRecording ? "Stop" : "Speak")
                  : "Connect"}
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
            <Metric icon={<Volume2 size={17} />} label="Mode" value={connectionModeLabel} />
          </div>

          <div className="transcript-panel connection-panel">
            <p className="label">Connection Type</p>
            <p className="connection-mode">{connectionDetails.mode}</p>
            <p>{connectionDetails.agent}</p>
            <p>{connectionDetails.path}</p>
          </div>

          {livekitConnected ? (
            <div className="api-line">
              <span>LiveKit</span>
              <code>{livekitRoomName} / {livekitIdentity}</code>
            </div>
          ) : null}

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
        autoPlay
        playsInline
        onPlay={() => {
          logAppEvent("info", "Audio element started playback", {
            livekitConnected,
          });
          if (livekitConnected) {
            setStatus("speaking");
            return;
          }
          setStatus("speaking");
        }}
        onPause={() => {
          if (livekitConnected) {
            if (isRemoteAudioPlaying()) {
              setStatus("speaking");
              return;
            }
            setStatus(getLocalMicTrack()?.enabled === false ? "idle" : "listening");
          }
        }}
        onPlaying={() => {
          logAppEvent("info", "Audio element confirmed playing", {
            livekitConnected,
            muted: audioRef.current?.muted,
            volume: audioRef.current?.volume,
          });
          if (livekitConnected) {
            setStatus("speaking");
          }
        }}
        onEnded={() => {
          if (livekitConnected) {
            setStatus(getLocalMicTrack()?.enabled === false ? "idle" : "listening");
            return;
          }
          if (!isHttpMode) {
            setStatus("idle");
            return;
          }
          setStatus("idle");
          if (mediaStream) {
            startRecording().catch((err) => {
              setError(err instanceof Error ? err.message : "Could not continue listening");
              setStatus("error");
            });
          }
        }}
        onError={() => {
          const mediaError = audioRef.current?.error;
          logAppEvent("error", "Audio element error", {
            code: mediaError?.code,
            message: mediaError?.message,
          });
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
