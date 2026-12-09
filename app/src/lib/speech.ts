// 음성 안내. 서버 TTS(OpenAI 또는 무료 Edge 신경망 음성)가 되면 그걸 쓰고,
// 안 되면 기기 음성 중 가장 품질 좋은 한국어 목소리로 즉시 대체한다.
// 문장은 대기열로 순서대로 읽는다. say()는 읽던 것을 끊고, sayNext()는 뒤에 붙인다.
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from 'expo-audio';
import * as Speech from 'expo-speech';
import { Platform } from 'react-native';

import { API_URL } from './api';

let ttsAvailable = false;
let deviceVoice: string | undefined;
let queue: string[] = [];
let playing = false;
let generation = 0; // stop()이 불리면 늘어나서, 진행 중이던 재생이 이어지지 않게 한다
let player: AudioPlayer | null = null;
let webAudio: HTMLAudioElement | null = null;
let cancelCurrent: (() => void) | null = null;

const CHUNK = 280; // 한 번에 합성할 최대 글자 수
const FIRST_CHUNK = 40; // 첫 묶음은 짧게 끊어 첫 소리가 빨리 나오게 한다
const START_TIMEOUT_MS = 8000; // 휴대폰 + 임시 주소(터널)에서는 첫 소리까지 더 걸릴 수 있다

// 휴대폰 브라우저(특히 iPhone)는 사용자가 화면을 누를 때 시작한 소리만 재생을 허용한다.
// 그래서 오디오 요소를 하나만 만들어 첫 터치 때 '잠금 해제'해 두고, 이후 모든 안내를 이 요소로 재생한다.
const SILENT_WAV =
  'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
let sharedAudio: HTMLAudioElement | null = null;
let unlocked = false;

function webAudioEl(): HTMLAudioElement {
  if (!sharedAudio) {
    sharedAudio = new Audio();
    sharedAudio.preload = 'auto';
    sharedAudio.setAttribute('playsinline', '');
  }
  return sharedAudio;
}

function unlockWebAudio() {
  if (unlocked || typeof window === 'undefined') return;
  unlocked = true;
  const a = webAudioEl();
  if (!a.src || a.paused) {
    a.src = SILENT_WAV;
    a.play().catch(() => { unlocked = false; });
  }
  try {
    // 기기 음성(speechSynthesis)도 첫 터치 안에서 한 번 말해 두어야 이후 타이머에서도 소리가 난다
    const u = new SpeechSynthesisUtterance(' ');
    u.volume = 0;
    window.speechSynthesis?.speak(u);
  } catch {
    // 지원하지 않으면 무시
  }
}

function installUnlock() {
  if (Platform.OS !== 'web' || typeof document === 'undefined') return;
  const onGesture = () => {
    unlockWebAudio();
    if (unlocked) {
      document.removeEventListener('touchend', onGesture, true);
      document.removeEventListener('pointerdown', onGesture, true);
      document.removeEventListener('click', onGesture, true);
    }
  };
  document.addEventListener('touchend', onGesture, true);
  document.addEventListener('pointerdown', onGesture, true);
  document.addEventListener('click', onGesture, true);
}

export async function initSpeech() {
  installUnlock();
  setAudioModeAsync({ playsInSilentMode: true }).catch(() => {});
  try {
    const res = await fetch(`${API_URL}/health`);
    ttsAvailable = Boolean((await res.json()).tts);
  } catch {
    ttsAvailable = false;
  }
  try {
    const voices = (await Speech.getAvailableVoicesAsync()).filter((v) => v.language?.startsWith('ko'));
    const score = (v: Speech.Voice) =>
      (v.quality === Speech.VoiceQuality.Enhanced ? 10 : 0) + (/premium|enhanced|neural|natural/i.test(v.name) ? 5 : 0) +
      // 기기에 설치된 유나를 먼저 쓴다. Chrome의 온라인 음성(Google)은 소리 없이 끝나거나 긴 문장이 끊길 수 있다
      (/유나|yuna/i.test(v.name) ? 20 : 0) - (/google/i.test(v.name) ? 5 : 0);
    deviceVoice = voices.sort((a, b) => score(b) - score(a))[0]?.identifier;
  } catch {
    deviceVoice = undefined;
  }
}

/** 짧은 신호음 (마이크 녹음 시작/종료 등). 웹에서 진동 대신 소리로 알려 준다. */
export function playCue(kind: 'start' | 'end' | 'done') {
  if (Platform.OS !== 'web' || typeof window === 'undefined') return;
  try {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime;
    const freqs = kind === 'start' ? [660, 880] : kind === 'end' ? [660, 440] : [523, 784];
    osc.frequency.setValueAtTime(freqs[0], now);
    osc.frequency.setValueAtTime(freqs[1], now + 0.08);
    gain.gain.setValueAtTime(0.12, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
    osc.start(now);
    osc.stop(now + 0.22);
    osc.onended = () => ctx.close().catch(() => {});
  } catch {
    // 오디오 컨텍스트가 막힌 환경은 무시
  }
}

const speakingListeners = new Set<(on: boolean) => void>();
let speakingNow = false;
function setSpeaking(on: boolean) {
  speakingNow = on;
  [...speakingListeners].forEach((f) => f(on));
}
/** 안내 음성이 시작되고 끝나는 것을 알려 준다. now=false면 지금 상태는 알리지 않고 다음 변화부터. */
export function onSpeaking(f: (on: boolean) => void, now = true) {
  speakingListeners.add(f);
  if (now) f(speakingNow);
  return () => { speakingListeners.delete(f); };
}

export const usingNaturalVoice = () => ttsAvailable;
export const isSpeaking = () => speakingNow;

function chunks(lines: string[]): string[] {
  const out: string[] = [];
  let cur = '';
  // 긴 문단도 문장 단위로 나눠야 첫 문장을 먼저 합성해 바로 읽을 수 있다
  const sentences = lines.flatMap((l) => l.match(/(?:\d\.(?=\d)|[^.?!。])+[.?!。]*/g) ?? []);
  const end = (t: string) => (/[?!]$/.test(t) ? t : `${t}.`); // '?.'처럼 겹치지 않게
  for (const raw of sentences) {
    const line = raw.trim().replace(/[.。]+$/, '');
    if (!line) continue;
    const limit = out.length ? CHUNK : FIRST_CHUNK;
    if (cur && cur.length + line.length + 2 > limit) {
      out.push(end(cur));
      cur = '';
    }
    cur = cur ? `${end(cur)} ${line}` : line;
  }
  if (cur) out.push(end(cur));
  return out;
}

function speakDevice(text: string): Promise<void> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      resolve();
    };
    cancelCurrent = finish;
    Speech.speak(text, {
      language: 'ko-KR',
      voice: deviceVoice,
      rate: 1.0,
      onDone: finish,
      onStopped: finish,
      onError: finish,
    });
  });
}

/** 웹은 브라우저 기본 Audio를 직접 쓴다. expo-audio의 AudioPlayerWeb은 onended/error 감지가 누락된다. */
function playNaturalWeb(text: string): Promise<boolean> {
  return new Promise((resolve) => {
    let started = false;
    let settled = false;
    const url = `${API_URL}/api/tts?text=${encodeURIComponent(text)}`;
    const audio = webAudioEl(); // 같은 요소를 다시 써야 iPhone에서 소리가 막히지 않는다
    audio.src = url;
    webAudio = audio;

    const done = (ok: boolean) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      audio.onplaying = null;
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      if (webAudio === audio) webAudio = null;
      resolve(ok);
    };

    cancelCurrent = () => done(true);
    audio.onplaying = () => {
      started = true;
      clearTimeout(timer);
    };
    audio.onended = () => done(true);
    audio.onerror = () => done(false); // 503 등 오류 시 8초 기다리지 않고 즉시 기기 음성으로 대체

    const timer = setTimeout(() => {
      if (!started) done(false);
    }, START_TIMEOUT_MS);

    audio.play().catch(() => done(false));
  });
}

function playNaturalNative(text: string): Promise<boolean> {
  return new Promise((resolve) => {
    let started = false;
    let settled = false;
    const done = (ok: boolean) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      sub.remove();
      p.remove();
      if (player === p) player = null;
      resolve(ok);
    };
    const p = createAudioPlayer({ uri: `${API_URL}/api/tts?text=${encodeURIComponent(text)}` });
    player = p;
    cancelCurrent = () => done(true);
    const sub = p.addListener('playbackStatusUpdate', (s) => {
      if (s.playing) {
        started = true;
        clearTimeout(timer);
      }
      if ('error' in s && s.error) done(false);
      if (s.didJustFinish) done(true);
    });
    const timer = setTimeout(() => !started && done(false), START_TIMEOUT_MS);
    p.play();
  });
}

function playNatural(text: string): Promise<boolean> {
  return Platform.OS === 'web' ? playNaturalWeb(text) : playNaturalNative(text);
}

async function pump(gen: number) {
  if (playing) return;
  playing = true;
  if (queue.length) setSpeaking(true);
  while (gen === generation && queue.length) {
    const text = queue.shift()!;
    const ok = ttsAvailable ? await playNatural(text) : false;
    if (gen !== generation) break;
    if (!ok) await speakDevice(text);
  }
  if (gen === generation) {
    playing = false;
    setSpeaking(false);
  }
}

/** 지금 읽던 것을 멈추고 새로 읽는다. */
export function say(lines: string[]) {
  stopSpeech();
  queue = chunks(lines);
  pump(generation);
}

/** 지금 읽던 것 뒤에 이어서 읽는다. */
export function sayNext(lines: string[]) {
  queue.push(...chunks(lines));
  pump(generation);
}

export function stopSpeech() {
  generation += 1;
  queue = [];
  playing = false;
  cancelCurrent?.();
  cancelCurrent = null;
  if (webAudio) {
    webAudio.pause();
    webAudio = null;
  }
  player?.remove();
  player = null;
  Speech.stop();
  setSpeaking(false);
}
