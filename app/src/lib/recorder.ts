// 꾹 누르는 동안 녹음하고, 동시에 말을 글로 바꿔 에이전트에게 보낸다.
// 지금은 웹(Chrome)만 지원한다.
import { Platform } from 'react-native';

type Rec = {
  lang: string; continuous: boolean; interimResults: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null;
  start: () => void; stop: () => void;
};

function recognizer(): Rec | null {
  if (Platform.OS !== 'web' || typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  const C = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return C ? new C() : null;
}

export type Recording = { stop: () => Promise<{ audio: Blob | null; text: string; error: string }> };

export async function startRecording(): Promise<Recording> {
  const rec = recognizer();
  if (!rec) throw new Error('이 기기에서는 아직 음성 인식을 지원하지 않습니다');
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const media = new MediaRecorder(stream);
  const parts: Blob[] = [];
  media.ondataavailable = (e) => parts.push(e.data);
  let text = '';
  let error = '';
  rec.lang = 'ko-KR';
  rec.continuous = true;
  rec.interimResults = true;
  rec.onresult = (e) => { text = Array.from(e.results).map((r) => r[0].transcript).join(' ').trim(); };
  const recognized = new Promise<void>((resolve) => { rec.onend = () => resolve(); rec.onerror = (e) => { error = e.error; resolve(); }; });
  media.start();
  rec.start();
  return {
    async stop() {
      const recorded = new Promise<void>((resolve) => { media.onstop = () => resolve(); });
      media.stop();
      rec.stop();
      await Promise.race([Promise.all([recorded, recognized]), new Promise((r) => setTimeout(r, 4000))]);
      stream.getTracks().forEach((t) => t.stop());
      return { audio: parts.length ? new Blob(parts, { type: media.mimeType }) : null, text, error };
    },
  };
}
