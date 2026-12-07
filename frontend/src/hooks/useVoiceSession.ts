/**
 * Voice session hook — manages WebSocket connection to the voice narration endpoint
 * and audio playback (24kHz). Supports both listen-only and mic (full duplex) modes.
 */
import { useState, useRef, useCallback, useEffect } from 'react';
import type { QuizQuestion } from '../types/lesson';
import type { CaptionCue, CaptionTurn } from '../board/captionTrack';
import { createPlayGate } from '../board/playGate';
import { wsUrl } from '../config/api';

/** Gemini Live streams s16le mono at this rate; the graph is built to match. */
const PLAYBACK_SAMPLE_RATE = 24000;
/** s16le: two bytes a sample. */
const PLAYBACK_BYTES_PER_SAMPLE = 2;

/**
 * Control frames the play gate holds until their audio is heard. Listed here so
 * the session recorder can be told about them at the same moment, keeping the
 * recorded timeline on the audio clock rather than on arrival order.
 */
const GATED_FRAMES = new Set([
  'advance_step',
  'turn_complete',
  'start_quiz',
  'quiz_question',
  'quiz_question_ready',
  'quiz_results',
  'narration_complete',
]);

export type VoiceStatus = 'idle' | 'connecting' | 'narrating' | 'complete' | 'error';

/** Why a session ended badly, and where it got to — so the caller can resume there. */
export interface VoiceError {
  /** Server taxonomy: 'quota_exhausted' | 'provider_unavailable' | 'internal'; 'transport' when the socket died with no frame. */
  code: string;
  /** Last step the server was narrating, or -1 if it never got that far. */
  step: number;
}

interface Transcript {
  role: string;
  text: string;
}

interface QuizResultAnswer {
  scene: number;
  question_index: number;
  selected: string | null;
  correct: string;
  is_correct: boolean;
}

export interface ServerQuizResults {
  total_questions: number;
  correct_count: number;
  score: number;
  passed: boolean;
  per_scene: { scene: number; scene_title: string; correct: number; total: number }[];
  answers: QuizResultAnswer[];
}

export interface UseVoiceSessionOptions {
  onAdvanceStep?: (step: number) => void;
  onNarrationComplete?: (quizResults?: ServerQuizResults) => void;
  onStartQuiz?: (scene: number, questions: QuizQuestion[]) => void;
  onQuizQuestion?: (scene: number, questionIndex: number) => void;
  onQuizQuestionReady?: (scene: number, questionIndex: number) => void;
  onQuizResults?: (scene: number, answers: QuizResultAnswer[]) => void;
  onTurnComplete?: () => void;
  /** Generic tap: every JSON control frame, for the session recorder. */
  onWsEvent?: (type: string, msg: Record<string, unknown>) => void;
  /** Fired once the 24kHz playback graph exists, for the session recorder. */
  onAudioGraphReady?: (ctx: AudioContext, node: AudioWorkletNode) => void;
}

// Float32 → Int16 PCM conversion
function float32ToInt16(buffer: Float32Array): Int16Array {
  const output = new Int16Array(buffer.length);
  for (let i = 0; i < buffer.length; i++) {
    const s = Math.max(-1, Math.min(1, buffer[i]));
    output[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return output;
}

export function useVoiceSession(options: UseVoiceSessionOptions = {}) {
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [currentNarrationStep, setCurrentNarrationStep] = useState(-1);
  const [transcript, setTranscript] = useState<Transcript[]>([]);
  const [liveTranscript, setLiveTranscript] = useState('');
  // Transcript deltas stamped with where they land in the narration audio —
  // the raw material the caption track turns into per-word highlight times.
  const [captionCues, setCaptionCues] = useState<CaptionCue[]>([]);
  // The stretch of audio the caption on screen is spoken over. Both ends are
  // step boundaries the server announced, so it pins the words to the voice
  // instead of to the burst pattern of the transcript deltas.
  const [captionTurn, setCaptionTurn] = useState<CaptionTurn>({ start: 0, end: null });
  const [liveUserTranscript, setLiveUserTranscript] = useState(''); // user mic speech live
  const [isMuted, setIsMuted] = useState(false);
  const [lastError, setLastError] = useState<VoiceError | null>(null);
  const [isMicActive, setIsMicActive] = useState(false);
  const [isMicMuted, setIsMicMuted] = useState(false);
  const isMicMutedRef = useRef(false); // ref to avoid stale closure in worklet callback

  const wsRef = useRef<WebSocket | null>(null);
  const playbackCtxRef = useRef<AudioContext | null>(null);
  const playbackNodeRef = useRef<AudioWorkletNode | null>(null);
  const captureCtxRef = useRef<AudioContext | null>(null);
  const captureNodeRef = useRef<AudioWorkletNode | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const optionsRef = useRef(options);
  optionsRef.current = options;

  // ws.onclose is registered once per session but read on every close, long after
  // the closure that created it. Reading `status` directly there captures the
  // value from THAT render forever — which is 'idle' — so the "was this a clean
  // finish?" guard never held and every close, including a completed lesson and
  // our own stopSession(), reported an error. A ref is the value at close time.
  const statusRef = useRef<VoiceStatus>(status);
  useEffect(() => { statusRef.current = status; }, [status]);

  // Set before we close the socket ourselves, so our own teardown is not
  // mistaken for the connection dropping.
  const intentionalCloseRef = useRef(false);

  // Last step the server told us it was narrating. The resume point when the
  // session dies without an error frame (a hard socket drop sends nothing).
  const lastServerStepRef = useRef(-1);

  // The server said the lesson is finished. `status` cannot stand in for this
  // any more: it now flips to 'complete' when the audio finishes PLAYING, so a
  // socket closing in the gap between the two would be read as a failure.
  const finishedRef = useRef(false);

  const currentModelTextRef = useRef('');

  // Every step boundary the server has announced, on the audio timeline. A
  // boundary is known the moment the frame ARRIVES but the caption it closes is
  // still being heard for seconds afterwards, so they are kept: when the gate
  // finally opens a turn, the boundary that ends it is usually already in here.
  const boundariesRef = useRef<number[]>([]);

  // Playback position. Refs, not state: re-rendering the whole board at this
  // rate would be absurd, and the caption component samples them from its own
  // animation frame instead.
  //
  // `played` comes from the worklet, ~24x a second, and stops while the context
  // is suspended — that freeze is what pauses the caption and the gate below.
  // `written` is counted HERE, off the bytes as they are forwarded, precisely
  // because the worklet's clock stops: a paused session still receives audio,
  // and stamping it with a frozen write head would let the gate fire on frames
  // whose narration has not been heard.
  const playedSecRef = useRef(0);
  const writtenSecRef = useRef(0);
  const getPlayedSec = useCallback(() => playedSecRef.current, []);

  // Control frames are applied when their audio is HEARD, not when it arrives.
  // See board/playGate.ts for why.
  const gateRef = useRef(createPlayGate());

  const drainGate = useCallback(() => {
    gateRef.current.drain(playedSecRef.current);
  }, []);

  /** File `run` at the current write head; run it now if playback is already there. */
  const gate = useCallback(
    (run: () => void) => {
      gateRef.current.push(writtenSecRef.current, run);
      drainGate();
    },
    [drainGate],
  );

  const cleanup = useCallback(() => {
    // Nothing queued may survive the audio it was waiting on.
    gateRef.current.clear();
    if (wsRef.current) {
      intentionalCloseRef.current = true;
      wsRef.current.close();
      wsRef.current = null;
    }
    if (playbackCtxRef.current) {
      playbackCtxRef.current.close();
      playbackCtxRef.current = null;
    }
    playbackNodeRef.current = null;
    if (captureCtxRef.current) {
      captureCtxRef.current.close();
      captureCtxRef.current = null;
    }
    captureNodeRef.current = null;
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
    setIsMicActive(false);
    setIsMicMuted(false);
  }, []);

  const sendQuizAnswer = useCallback(
    (scene: number, questionIndex: number, selected: string | null) => {
      console.log(`[Voice] Sending quiz_answer: scene=${scene} Q${questionIndex} selected=${selected}`);
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(
          JSON.stringify({
            type: 'quiz_answer',
            scene,
            question_index: questionIndex,
            selected,
          }),
        );
      }
    },
    [],
  );

  const sendTextInput = useCallback((text: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'text_input', text }));
    }
  }, []);

  /** Start mic capture and stream PCM to the WebSocket. */
  const startMic = useCallback(async () => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStreamRef.current = stream;

      const captureCtx = new AudioContext({ sampleRate: 16000 });
      captureCtxRef.current = captureCtx;
      await captureCtx.audioWorklet.addModule('/audio-capture.js');
      const captureNode = new AudioWorkletNode(captureCtx, 'pcm-recorder-processor');
      captureNodeRef.current = captureNode;

      const source = captureCtx.createMediaStreamSource(stream);
      source.connect(captureNode);

      captureNode.port.onmessage = (event: MessageEvent<Float32Array>) => {
        if (wsRef.current?.readyState !== WebSocket.OPEN) return;
        if (isMicMutedRef.current) return;
        const int16 = float32ToInt16(event.data);
        wsRef.current.send(int16.buffer);
      };

      setIsMicActive(true);
      console.log('[Voice] Mic capture started at 16kHz');
    } catch (err) {
      console.error('[Voice] Mic access denied or failed:', err);
    }
  }, [isMicMuted]);

  const stopMic = useCallback(() => {
    if (captureCtxRef.current) {
      captureCtxRef.current.close();
      captureCtxRef.current = null;
    }
    captureNodeRef.current = null;
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
    setIsMicActive(false);
  }, []);

  const toggleMicMute = useCallback(() => {
    setIsMicMuted((prev) => {
      isMicMutedRef.current = !prev;
      return !prev;
    });
  }, []);

  const startSession = useCallback(
    async (
      lesson: Record<string, unknown> | object,
      opts: { language?: string; enableMic?: boolean; startStep?: number } = {},
    ): Promise<boolean> => {
      // A live socket already exists. Report the refusal instead of resolving —
      // a silent success here made callers mark a session that never opened as
      // active and playing.
      if (wsRef.current) return false;

      const { language = 'english', enableMic = false, startStep = 0 } = opts;
      const resuming = startStep > 0;

      setStatus('connecting');
      setLastError(null);
      // A resume continues one lesson; wiping the transcript would erase what the
      // learner has already been told. A fresh start clears it.
      if (!resuming) setTranscript([]);
      setLiveTranscript('');
      setCaptionCues([]);
      setCaptionTurn({ start: 0, end: null });
      boundariesRef.current = [];
      setCurrentNarrationStep(resuming ? startStep : -1);
      lastServerStepRef.current = resuming ? startStep : -1;
      intentionalCloseRef.current = false;
      finishedRef.current = false;
      currentModelTextRef.current = '';
      // A queue left over from the previous session belongs to audio that no
      // longer exists, and its clock restarts at zero — it would all fire at once.
      gateRef.current.clear();

      try {
        // 1. Playback AudioContext at 24kHz
        const playbackCtx = new AudioContext({ sampleRate: PLAYBACK_SAMPLE_RATE });
        playbackCtxRef.current = playbackCtx;
        await playbackCtx.audioWorklet.addModule('/audio-playback.js');
        const playbackNode = new AudioWorkletNode(playbackCtx, 'pcm-player-processor');
        playbackNode.connect(playbackCtx.destination);
        playbackNodeRef.current = playbackNode;
        playedSecRef.current = 0;
        writtenSecRef.current = 0;
        playbackNode.port.onmessage = (e: MessageEvent) => {
          const d = e.data as { type?: string; played?: number; written?: number };
          if (d?.type !== 'clock') return;
          playedSecRef.current = (d.played ?? 0) / PLAYBACK_SAMPLE_RATE;
          // ~24x a second while the context runs, never while it is suspended:
          // the queued board events advance in step with the voice, and freeze
          // with it. This is the only thing that moves them.
          drainGate();
        };
        try {
          optionsRef.current.onAudioGraphReady?.(playbackCtx, playbackNode);
        } catch { /* recorder issues must never break the session */ }

        // 2. WebSocket
        const sessionId = 'voice-' + Date.now();
        const ws = new WebSocket(wsUrl(`/ws/voice/${sessionId}`));
        ws.binaryType = 'arraybuffer';
        wsRef.current = ws;

        ws.onopen = () => {
          ws.send(
            JSON.stringify({
              type: 'start_lesson',
              lesson,
              language,
              enable_mic: enableMic,
              start_step: startStep,
            }),
          );
          setStatus('narrating');
        };

        ws.onmessage = (event) => {
          if (event.data instanceof ArrayBuffer) {
            // Audio from Gemini → playback worklet. Count it before handing it
            // over: this is the write head every control frame is stamped with.
            writtenSecRef.current +=
              event.data.byteLength / PLAYBACK_BYTES_PER_SAMPLE / PLAYBACK_SAMPLE_RATE;
            playbackNodeRef.current?.port.postMessage(event.data);
          } else {
            const msg = JSON.parse(event.data);
            const tap = (extra?: Record<string, unknown>) => {
              try {
                optionsRef.current.onWsEvent?.(msg.type, extra ? { ...msg, ...extra } : msg);
              } catch { /* recorder issues must never break the session */ }
            };
            // The frames the gate holds are recorded when they are RELEASED,
            // not when they arrive. A recording's clock is its audio, so
            // stamping them on arrival wrote a timeline in which every step
            // advance — and so the whole replayed board — ran seconds ahead of
            // the recorded voice. Ungated frames are recorded as they land.
            const gateTap = (run: () => void, extra?: Record<string, unknown>) =>
              gate(() => {
                tap(extra);
                run();
              });
            if (!GATED_FRAMES.has(msg.type)) tap();

            switch (msg.type) {
              case 'advance_step': {
                console.log(`[Voice] advance_step: ${msg.step}`);
                // Immediate, both of them: the resume point must be current the
                // instant the socket dies, and the finished step's text has to be
                // taken now — by the time the gate opens the ref already holds
                // the NEXT step's deltas.
                lastServerStepRef.current = msg.step;
                const finished = currentModelTextRef.current;
                currentModelTextRef.current = '';
                const step = msg.step;
                // Cues for the step now starting arrive during the previous
                // step's playback, so the boundary prunes rather than clears —
                // wiping the list here would delete captions not yet spoken.
                const boundary = writtenSecRef.current;
                boundariesRef.current.push(boundary);
                // Close the turn ON SCREEN now. It is still playing, but its
                // exact end is known the instant the server announces the next
                // step — and an exact end is what stops its caption drifting.
                setCaptionTurn((prev) =>
                  prev.end === null && boundary > prev.start ? { ...prev, end: boundary } : prev,
                );
                gateTap(() => {
                  setCurrentNarrationStep(step);
                  if (finished) setTranscript((prev) => [...prev, { role: 'model', text: finished }]);
                  setLiveTranscript(currentModelTextRef.current);
                  setCaptionCues((prev) => prev.filter((c) => c.at >= boundary));
                  // Generation runs ahead of playback, so by the time this turn
                  // starts being heard the boundary that ends it has often
                  // already been announced. Use it if it has.
                  setCaptionTurn({
                    start: boundary,
                    end: boundariesRef.current.find((b) => b > boundary) ?? null,
                  });
                  optionsRef.current.onAdvanceStep?.(step);
                }, { at: boundary });
                break;
              }

              case 'transcript':
                if (msg.role === 'model') {
                  currentModelTextRef.current += msg.text;
                  setLiveTranscript(currentModelTextRef.current);
                  // `at` is the server's position in the audio stream. Falling
                  // back to our own write head keeps captions working against a
                  // backend too old to send it — only less precisely.
                  setCaptionCues((prev) => [
                    ...prev,
                    { text: String(msg.text ?? ''), at: Number(msg.at ?? writtenSecRef.current) },
                  ]);
                } else if (msg.role === 'user') {
                  // User's voice transcription — show live + add to history
                  setLiveUserTranscript((prev) => prev + msg.text);
                  setTranscript((prev) => [...prev, { role: 'user', text: msg.text }]);
                }
                break;

              case 'interrupted':
                console.log('[Voice] interrupted');
                playbackNodeRef.current?.port.postMessage({ command: 'endOfAudio' });
                setCaptionCues([]); // queued audio is dropped; its captions with it
                // Whatever is said next starts from the head, not from a span
                // that belonged to audio nobody will hear.
                setCaptionTurn({ start: writtenSecRef.current, end: null });
                setLiveUserTranscript(''); // clear user bubble on interrupt
                break;

              case 'turn_complete':
                console.log('[Voice] turn_complete');
                setLiveUserTranscript(''); // user finished speaking, AI responded
                gateTap(() => optionsRef.current.onTurnComplete?.());
                break;

              case 'start_quiz': {
                console.log(`[Voice] start_quiz: scene=${msg.scene}, ${msg.questions?.length} questions`);
                const { scene, questions } = msg;
                gateTap(() => optionsRef.current.onStartQuiz?.(scene, questions));
                break;
              }

              case 'quiz_question': {
                console.log(`[Voice] quiz_question: scene=${msg.scene} Q${msg.question_index}`);
                const { scene, question_index: qi } = msg;
                gateTap(() => optionsRef.current.onQuizQuestion?.(scene, qi));
                break;
              }

              case 'quiz_question_ready': {
                console.log(`[Voice] quiz_question_ready: scene=${msg.scene} Q${msg.question_index}`);
                // The answer timer starts here, so this one especially must wait
                // until the question has actually been read out.
                const { scene, question_index: qi } = msg;
                gateTap(() => optionsRef.current.onQuizQuestionReady?.(scene, qi));
                break;
              }

              case 'quiz_results': {
                console.log(`[Voice] quiz_results: scene=${msg.scene}`, msg.answers);
                const { scene, answers } = msg;
                gateTap(() => optionsRef.current.onQuizResults?.(scene, answers));
                break;
              }

              case 'narration_complete': {
                console.log('[Voice] narration_complete', msg.quiz_results ? `score=${msg.quiz_results.score}%` : 'no quiz');
                finishedRef.current = true;
                const tail = currentModelTextRef.current;
                currentModelTextRef.current = '';
                const quizResults = msg.quiz_results ?? undefined;
                // Last boundary of the lesson: the final turn's caption gets a
                // real end instead of a reading-rate guess.
                const endAt = writtenSecRef.current;
                boundariesRef.current.push(endAt);
                setCaptionTurn((prev) =>
                  prev.end === null && endAt > prev.start ? { ...prev, end: endAt } : prev,
                );
                // Gated like the rest: the server is done GENERATING, the
                // learner is not done LISTENING. Ending here on arrival is what
                // cut a paused lesson short.
                gateTap(() => {
                  if (tail) setTranscript((prev) => [...prev, { role: 'model', text: tail }]);
                  setStatus('complete');
                  optionsRef.current.onNarrationComplete?.(quizResults);
                });
                break;
              }

              case 'error': {
                // The server names the cause and where it stopped (backend/main.py
                // classify_voice_error). Keep both: the cause drives what we tell
                // the learner, the step drives where Continue picks up.
                const step = typeof msg.step === 'number' ? msg.step : lastServerStepRef.current;
                console.error(`[Voice] error: code=${msg.code ?? 'unknown'} step=${step}`, msg.message);
                setLastError({ code: msg.code ?? 'internal', step });
                setStatus('error');
                break;
              }
            }
          }
        };

        ws.onerror = () => {
          console.error('[Voice] WebSocket error');
          if (finishedRef.current) return;
          setLastError((prev) => prev ?? { code: 'transport', step: lastServerStepRef.current });
          setStatus('error');
        };

        ws.onclose = (ev) => {
          console.log(`[Voice] WebSocket closed: code=${ev.code}`);
          // We closed it — stopSession, a restart, or unmount. Not a failure.
          if (intentionalCloseRef.current) return;
          // The lesson is already told in full; the audio is just still playing
          // out of the buffer. Nothing is lost, so this is not an error.
          if (finishedRef.current) return;
          // Read the CURRENT status, not the one this closure was born with.
          if (statusRef.current === 'complete' || statusRef.current === 'error') return;
          // Closed with no error frame: the socket dropped rather than the server
          // reporting a cause, so name it transport and resume where we got to.
          setLastError((prev) => prev ?? { code: 'transport', step: lastServerStepRef.current });
          setStatus('error');
        };

        return true;
      } catch (err) {
        console.error('Voice session start error:', err);
        setLastError({ code: 'transport', step: -1 });
        setStatus('error');
        cleanup();
        return false;
      }
    },
    [cleanup, drainGate, gate],
  );

  /**
   * Pause the lesson — both ends of it.
   *
   * Suspending the context stops the voice and freezes the gate, so the board
   * stops with it. Telling the SERVER is the other half: left running it keeps
   * prompting Gemini for the next step, and since Gemini generates far faster
   * than it speaks, a few minutes paused would run the lesson to the end and
   * overflow the 180-second playback buffer with narration never heard.
   */
  const pauseAudio = useCallback(async () => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'pause' }));
    }
    if (playbackCtxRef.current && playbackCtxRef.current.state === 'running') {
      await playbackCtxRef.current.suspend();
      setIsMuted(true);
    }
  }, []);

  const resumeAudio = useCallback(async () => {
    if (playbackCtxRef.current && playbackCtxRef.current.state === 'suspended') {
      await playbackCtxRef.current.resume();
      setIsMuted(false);
    }
    // After the context, so the queued step for the audio already buffered is
    // drawn before the server is asked for the next one.
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'resume' }));
    }
  }, []);

  const stopSession = useCallback(() => {
    cleanup();
    setStatus('idle');
    setIsMuted(false);
    finishedRef.current = false;
    setLastError(null);
    setLiveTranscript('');
    setCaptionCues([]);
    setCaptionTurn({ start: 0, end: null });
    boundariesRef.current = [];
    currentModelTextRef.current = '';
  }, [cleanup]);

  // Cleanup on unmount
  useEffect(() => cleanup, [cleanup]);

  return {
    status,
    lastError,
    currentNarrationStep,
    transcript,
    liveTranscript,
    liveUserTranscript,
    captionCues,
    captionTurn,
    getPlayedSec,
    isMuted,
    isMicActive,
    isMicMuted,
    startSession,
    stopSession,
    pauseAudio,
    resumeAudio,
    sendQuizAnswer,
    sendTextInput,
    startMic,
    stopMic,
    toggleMicMute,
  };
}
