// 말하는 동안 음성을 글로 바꾸고(Web Speech API), 가능하면 다시 듣기용 녹음(MediaRecorder)도 함께 남긴다.
// 지금은 웹(Chrome/Edge 등 SpeechRecognition 지원 브라우저)에서 동작한다.
import { Platform } from 'react-native';

type RecResultEvent = {
  results: ArrayLike<{ isFinal?: boolean; 0: { transcript: string } }>;
};

type Rec = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: RecResultEvent) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onstart?: (() => void) | null;
  onaudiostart?: (() => void) | null;
  onspeechstart?: (() => void) | null;
  start: () => void;
  stop: () => void;
};

function recognizer(): Rec | null {
  if (Platform.OS !== 'web' || typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  const C = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return C ? new C() : null;
}

export const supportsVoiceInput = () => recognizer() !== null;

export type Recording = {
  stop: () => Promise<{ audio: Blob | null; text: string; error: string; diag: string }>;
};

// 휴대폰(터치 화면)에서는 다시 듣기용 녹음을 하지 않는다.
// 녹음(getUserMedia)이 마이크를 함께 잡으면 음성 인식이 소리를 잘 못 받고,
// iPhone은 이후 안내 음성을 작은 통화용 스피커로 내보내 잘 들리지 않는다.
const SILENCE_MS = 8000;
const isTouchDevice = () =>
  typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches;

/** 브라우저마다 결과 목록이 '이어지는 조각'이거나 '누적된 전체 문장'이라, 겹치는 부분 없이 합친다 */
function mergeTranscripts(parts: string[]): string {
  let text = '';
  for (const raw of parts) {
    const t = raw.trim();
    if (!t) continue;
    if (!text || t.startsWith(text)) text = t;
    else if (!text.includes(t)) text = `${text} ${t}`;
  }
  return text;
}

export async function startRecording(onInterim?: (text: string) => void): Promise<Recording> {
  const rec = recognizer();
  if (!rec) {
    throw new Error('이 브라우저에서는 음성 인식을 지원하지 않습니다. 아래 질문 탭에서 글로 물어보세요');
  }
  const touch = isTouchDevice();

  // MediaRecorder는 '이전 대화에서 내 목소리 다시 듣기'용 보조 기능이다.
  // 마이크 동시 점유 문제나 권한 오류가 나더라도 음성 인식 자체는 시도한다.
  let stream: MediaStream | null = null;
  let media: MediaRecorder | null = null;
  const parts: Blob[] = [];
  try {
    if (!touch && navigator.mediaDevices?.getUserMedia) {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (typeof MediaRecorder !== 'undefined') {
        media = new MediaRecorder(stream);
        media.ondataavailable = (e) => { if (e.data.size > 0) parts.push(e.data); };
        media.start();
      }
    }
  } catch (e) {
    // 권한 거부는 바로 사용자에게 알린다
    if (e instanceof Error && e.name === 'NotAllowedError') throw e;
  }

  let text = '';
  let error = '';
  let ended = false;
  // 원인 파악용 기록: 인식이 어디까지 진행됐는지(시작·마이크·말소리·결과·오류)
  const t0 = Date.now();
  const steps: string[] = [];
  const mark = (s: string) => steps.push(`${s}@${Date.now() - t0}`);
  let heard = false;
  let stopping = false;
  let retried = false;
  let silence: ReturnType<typeof setTimeout> | null = null;
  const clearSilence = () => { if (silence) clearTimeout(silence); silence = null; };
  rec.onstart = () => mark('start');
  rec.onaudiostart = () => {
    mark('audio');
    // 마이크는 열렸는데 8초 동안 말소리가 없으면 자동으로 끝낸다 (이후 안내는 'silent')
    clearSilence();
    silence = setTimeout(() => { if (!heard) { stopping = true; try { rec.stop(); } catch { /* 무시 */ } } }, SILENCE_MS);
  };
  rec.onspeechstart = () => { heard = true; clearSilence(); mark('speech'); };

  rec.lang = 'ko-KR';
  // iPhone Safari는 연속 인식(continuous)에서 결과를 주지 않는 경우가 있어 휴대폰에서는 한 문장 인식을 쓴다
  rec.continuous = !touch;
  rec.interimResults = true;
  rec.onresult = (e) => {
    mark(`result${e.results.length}`);
    const joined = mergeTranscripts(Array.from(e.results).map((r) => r[0].transcript));
    if (joined) {
      text = joined;
      onInterim?.(joined);
    }
  };

  let resolveRec!: () => void;
  const recognized = new Promise<void>((resolve) => { resolveRec = resolve; });
  rec.onend = () => {
    mark('end');
    clearSilence();
    // 시작도 못 하고 스스로 끝났으면(iPhone이 가끔 그렇다) 한 번만 다시 시도한다
    if (!stopping && !retried && !text && !heard && Date.now() - t0 < 3000) {
      retried = true;
      mark('retry');
      try { rec.start(); return; } catch { /* 아래에서 종료 처리 */ }
    }
    ended = true;
    resolveRec();
  };
  rec.onerror = (e) => {
    mark(`error:${e.error}`);
    // 말하기 전 잠깐 침묵으로 나오는 no-speech는 텍스트가 이미 있으면 무시한다
    if (e.error !== 'no-speech' || !text) error = e.error;
    clearSilence();
    ended = true;
    resolveRec();
  };

  try {
    rec.start();
  } catch (e) {
    stream?.getTracks().forEach((t) => t.stop());
    throw e;
  }

  return {
    async stop() {
      const recorded = media && media.state !== 'inactive'
        ? new Promise<void>((resolve) => {
            media!.onstop = () => resolve();
            try { media!.stop(); } catch { resolve(); }
          })
        : Promise.resolve();

      stopping = true;
      clearSilence();
      if (!ended) {
        try { rec.stop(); } catch { resolveRec(); }
      }
      await Promise.race([
        Promise.all([recorded, recognized]),
        new Promise((r) => setTimeout(r, 2500)),
      ]);
      stream?.getTracks().forEach((t) => t.stop());
      const audio = parts.length && media ? new Blob(parts, { type: media.mimeType || 'audio/webm' }) : null;
      mark('stop');
      const nav = navigator as Navigator & { standalone?: boolean };
      const diag = `touch=${touch} standalone=${Boolean(nav.standalone)} steps=${steps.join(',')} text=${text.length}`;
      // 말소리가 한 번도 안 잡힌 채 끝났으면 '소리가 안 들어옴'으로 구분한다
      const failure = !text.trim() && !heard && (!error || error === 'aborted' || error === 'no-speech') ? 'silent' : error;
      return { audio, text: text.trim(), error: text.trim() ? '' : failure, diag };
    },
  };
}
