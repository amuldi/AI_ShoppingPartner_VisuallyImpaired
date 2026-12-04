// 음성 안내. 서버 TTS(OpenAI, 자연스러운 사람 목소리)가 되면 그걸 쓰고,
// 안 되면 기기 음성 중 가장 품질 좋은 한국어 목소리로 대체한다.
// 문장은 대기열로 순서대로 읽는다. say()는 읽던 것을 끊고, sayNext()는 뒤에 붙인다.
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from 'expo-audio';
import * as Speech from 'expo-speech';

import { API_URL } from './api';

let ttsAvailable = false;
let deviceVoice: string | undefined;
let queue: string[] = [];
let playing = false;
let generation = 0; // stop()이 불리면 늘어나서, 진행 중이던 재생이 이어지지 않게 한다
let player: AudioPlayer | null = null;
let cancelCurrent: (() => void) | null = null;

const CHUNK = 280; // 한 번에 합성할 최대 글자 수 (첫 소리까지의 지연을 줄인다)
const START_TIMEOUT_MS = 8000;

export async function initSpeech() {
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

function chunks(lines: string[]): string[] {
  const out: string[] = [];
  let cur = '';
  for (const raw of lines) {
    const line = raw.trim().replace(/[.。]$/, '');
    if (!line) continue;
    if (cur && cur.length + line.length + 2 > CHUNK) {
      out.push(cur);
      cur = '';
    }
    cur = cur ? `${cur}. ${line}` : line;
  }
  if (cur) out.push(cur + '.');
  return out;
}

function speakDevice(text: string): Promise<void> {
  return new Promise((resolve) => {
    cancelCurrent = resolve;
    Speech.speak(text, {
      language: 'ko-KR',
      voice: deviceVoice,
      rate: 1.0,
      onDone: () => resolve(),
      onStopped: () => resolve(),
      onError: () => resolve(),
    });
  });
}

function playNatural(text: string): Promise<boolean> {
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
      if (s.playing) started = true;
      if (s.didJustFinish) done(true);
    });
    // 서버가 503(키 없음)이거나 느리면 시작하지 못한다 → 기기 음성으로 대체
    const timer = setTimeout(() => !started && done(false), START_TIMEOUT_MS);
    p.play();
  });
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
  player?.remove();
  player = null;
  Speech.stop();
  setSpeaking(false);
}
