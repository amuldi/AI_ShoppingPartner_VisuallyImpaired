// 컴퓨터(마우스) 브라우저에서 버튼 조작 없이 택 자동 인식 또는 음성("찍어")으로 촬영한다.
// - tag 모드: 실시간 프레임 분석으로 택의 선명한 글씨·윤곽과 손떨림 멈춤이 감지되면 자동으로 촬영한다.
// - garment 모드: 옷을 비추고 말로 "찍어/촬영/찰칵" 하거나 잠시 멈춰 있으면 자동으로 촬영한다.
// 휴대폰 브라우저와 앱은 기본 카메라가 더 선명하므로 이 기능을 쓰지 않는다.
import { Platform } from 'react-native';

import { isSpeaking, onSpeaking, playCue } from './speech';

export const canUseWebcam = () =>
  Platform.OS === 'web' && !!navigator.mediaDevices?.getUserMedia && window.matchMedia('(pointer: fine)').matches;

export type CaptureMode = 'tag' | 'garment';

type VoiceRec = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { results: ArrayLike<{ 0: { transcript: string } }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  start: () => void;
  stop: () => void;
};

const SNAP_WORDS = /찍어|찍자|찍고|촬영|찰칵|지금|이거|됐어|여기/;
const CANCEL_WORDS = /취소|그만|닫아|안\s*할래|멈춰/;

function createVoiceShutter(): VoiceRec | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: new () => VoiceRec; webkitSpeechRecognition?: new () => VoiceRec };
  const C = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!C) return null;
  const rec = new C();
  rec.lang = 'ko-KR';
  rec.continuous = true;
  rec.interimResults = true;
  return rec;
}

/** 160x120 축소 프레임에서 중앙 영역의 선명도(글씨/윤곽 밀도)와 직전 프레임 대비 움직임을 계산한다 */
function analyzeFrame(
  video: HTMLVideoElement,
  work: HTMLCanvasElement,
  ctx: CanvasRenderingContext2D,
  prevGray: Uint8Array | null,
) {
  const W = work.width;
  const H = work.height;
  ctx.drawImage(video, 0, 0, W, H);
  const { data } = ctx.getImageData(0, 0, W, H);
  const gray = new Uint8Array(W * H);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
    gray[i] = (data[p] * 77 + data[p + 1] * 150 + data[p + 2] * 29) >> 8;
  }

  // 중앙 64% 영역(택이 위치할 영역) 검사
  const x0 = Math.floor(W * 0.18);
  const x1 = Math.floor(W * 0.82);
  const y0 = Math.floor(H * 0.18);
  const y1 = Math.floor(H * 0.82);

  let diffSum = 0;
  let edgeSum = 0;
  let strongEdges = 0;
  let brightPx = 0;
  let darkPx = 0;
  let count = 0;

  for (let y = y0; y < y1; y++) {
    const row = y * W;
    for (let x = x0; x < x1; x++) {
      const idx = row + x;
      const g = gray[idx];
      if (prevGray) diffSum += Math.abs(g - prevGray[idx]);
      const gx = Math.abs(gray[idx + 1] - gray[idx - 1]);
      const gy = Math.abs(gray[idx + W] - gray[idx - W]);
      const mag = (gx + gy) >> 1;
      edgeSum += mag;
      if (mag >= 24) strongEdges++;
      if (g >= 185) brightPx++;
      else if (g <= 75) darkPx++;
      count++;
    }
  }

  return {
    gray,
    motion: prevGray ? diffSum / count : 999,
    sharpness: edgeSum / count,
    edgeRatio: strongEdges / count,
    hasLabelContrast: brightPx / count > 0.12 && darkPx / count > 0.04,
  };
}

export async function captureFromWebcam(
  onReady: () => void,
  options?: { mode?: CaptureMode; onHint?: () => void },
): Promise<Blob | null> {
  const mode: CaptureMode = options?.mode ?? 'tag';
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { width: { ideal: 1920 }, height: { ideal: 1080 }, facingMode: { ideal: 'environment' } },
  });

  const layer = document.createElement('div');
  layer.style.cssText =
    'position:fixed;inset:0;z-index:1000;background:#000;display:flex;align-items:center;justify-content:center';

  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.srcObject = stream;
  // 좌우 반전 없음: 택과 옷을 자연스럽게 맞출 수 있도록
  video.style.cssText = 'max-width:100%;max-height:100%;object-fit:contain;cursor:pointer';

  // 글자 없는 상태 테두리(택/옷이 잡히면 초록색으로 빛남)
  const guideRing = document.createElement('div');
  guideRing.style.cssText =
    'position:absolute;width:64%;height:56%;max-width:520px;max-height:420px;border:4px solid rgba(255,255,255,0.45);border-radius:28px;pointer-events:none;transition:border-color 0.2s,box-shadow 0.2s';

  const close = document.createElement('button');
  close.type = 'button';
  close.setAttribute('aria-label', '촬영 취소');
  close.textContent = '✕';
  close.style.cssText =
    'position:absolute;top:24px;right:24px;width:64px;height:64px;border-radius:50%;border:2px solid #8E8E93;background:#1C1C1E;color:#fff;font-size:28px;cursor:pointer;z-index:3';

  layer.append(video, guideRing, close);
  document.body.append(layer);

  return new Promise((resolve, reject) => {
    let done = false;
    let poll: ReturnType<typeof setInterval> | undefined;
    let hintTimer: ReturnType<typeof setTimeout> | undefined;
    let shutter: VoiceRec | null = null;
    let offSpeaking: (() => void) | null = null;
    let voiceArmed = false;

    const work = document.createElement('canvas');
    work.width = 160;
    work.height = 120;
    const workCtx = work.getContext('2d', { willReadFrequently: true })!;

    const cleanup = () => {
      if (poll) clearInterval(poll);
      if (hintTimer) clearTimeout(hintTimer);
      offSpeaking?.();
      if (shutter) {
        shutter.onend = null;
        shutter.onresult = null;
        shutter.onerror = null;
        try { shutter.stop(); } catch {}
        shutter = null;
      }
      window.removeEventListener('keydown', onKey);
      stream.getTracks().forEach((t) => t.stop());
      layer.remove();
    };

    const finish = (blob: Blob | null) => {
      if (done) return;
      done = true;
      cleanup();
      resolve(blob);
    };

    const take = () => {
      if (done || !video.videoWidth) return;
      playCue('done');
      guideRing.style.borderColor = '#16D873';
      guideRing.style.boxShadow = '0 0 0 8px rgba(22,216,115,0.45)';
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d')!.drawImage(video, 0, 0);
      canvas.toBlob((blob) => finish(blob), 'image/jpeg', 0.92);
    };

    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') finish(null);
      else if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        take();
      }
    };
    window.addEventListener('keydown', onKey);
    video.onclick = take;
    close.onclick = () => finish(null);

    const armVoiceShutter = () => {
      if (done || voiceArmed) return;
      voiceArmed = true;
      const rec = createVoiceShutter();
      if (!rec) return;
      shutter = rec;
      rec.onresult = (e) => {
        if (done || isSpeaking()) return;
        const transcript = Array.from(e.results)
          .map((r) => r[0].transcript)
          .join(' ')
          .trim();
        if (CANCEL_WORDS.test(transcript)) return finish(null);
        if (SNAP_WORDS.test(transcript)) return take();
      };
      rec.onend = () => {
        // 촬영 전이라면 계속 들을 수 있게 재시작
        if (!done && shutter === rec) {
          setTimeout(() => {
            if (!done && shutter === rec) {
              try { rec.start(); } catch {}
            }
          }, 250);
        }
      };
      rec.onerror = () => {};
      try { rec.start(); } catch {}
    };

    const startDetection = () => {
      let prevGray: Uint8Array | null = null;
      let baselineEdge = 0;
      let baselineSamples = 0;
      let lockStreak = 0;
      let steadyStreak = 0;
      const startedAt = Date.now();

      poll = setInterval(() => {
        if (done || !video.videoWidth) return;
        const m = analyzeFrame(video, work, workCtx, prevGray);
        prevGray = m.gray;

        const elapsed = Date.now() - startedAt;
        // 처음 1초는 자동 노출/초점 안정화 + 배경 기준치 측정
        if (elapsed < 1000) {
          baselineEdge += m.edgeRatio;
          baselineSamples++;
          return;
        }
        const baseEdge = baselineSamples ? baselineEdge / baselineSamples : 0.04;
        const steady = m.motion < 9.5;

        if (mode === 'tag') {
          // 택 감지: 손떨림이 멈추고, 중앙에 선명한 글씨/라벨 윤곽이 뚜렷하게 잡힐 때 자동 촬영
          const tagDetected =
            (m.edgeRatio >= 0.08 && m.sharpness >= 13 && m.hasLabelContrast) ||
            (m.edgeRatio >= Math.max(0.055, baseEdge * 1.38) && m.sharpness >= 11);

          if (steady && tagDetected) {
            lockStreak++;
            guideRing.style.borderColor = '#16D873';
            guideRing.style.boxShadow = '0 0 0 4px rgba(22,216,115,0.35)';
            if (lockStreak >= 3) {
              take();
            }
          } else {
            lockStreak = Math.max(0, lockStreak - 1);
            guideRing.style.borderColor = steady ? '#FFD400' : 'rgba(255,255,255,0.45)';
            guideRing.style.boxShadow = 'none';
          }
        } else {
          // 옷 촬영 모드: 안내 음성이 끝난 뒤 말로 "찍어" 하거나 2.2초간 가만히 비추면 자동 촬영
          if (isSpeaking()) return;
          if (steady && m.sharpness >= 6) {
            steadyStreak++;
            guideRing.style.borderColor = '#16D873';
            if (steadyStreak >= 9) {
              take();
            }
          } else {
            steadyStreak = 0;
            guideRing.style.borderColor = 'rgba(255,255,255,0.5)';
          }
        }
      }, 250);

      if (mode === 'tag' && options?.onHint) {
        hintTimer = setTimeout(() => {
          if (!done) options.onHint?.();
        }, 5500);
      }
    };

    video
      .play()
      .then(() => {
        onReady();
        // TTS 안내 음성이 끝난 직후에 음성 셔터를 켜서 안내 멘트가 스스로 촬영을 누르지 않게 막는다
        let armedByTimer: ReturnType<typeof setTimeout> | undefined;
        offSpeaking = onSpeaking((on) => {
          if (!on) {
            if (armedByTimer) clearTimeout(armedByTimer);
            setTimeout(armVoiceShutter, 250);
          }
        }, false);
        armedByTimer = setTimeout(() => {
          if (!isSpeaking()) armVoiceShutter();
        }, 4500);
        startDetection();
      })
      .catch((e) => {
        finish(null);
        reject(e);
      });
  });
}
