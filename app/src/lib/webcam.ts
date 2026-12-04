// 컴퓨터(마우스) 브라우저에서는 파일 선택 창 대신 웹캠으로 택을 찍는다.
// 휴대폰 브라우저와 앱은 기본 카메라가 더 선명하므로 이 기능을 쓰지 않는다.
import { Platform } from 'react-native';

export const canUseWebcam = () =>
  Platform.OS === 'web' && !!navigator.mediaDevices?.getUserMedia && window.matchMedia('(pointer: fine)').matches;

const AUTO_SHOT_MS = 6000;

/** 미리보기를 띄우고, 누르거나 시간이 지나면 찍는다. 취소하면 null */
export async function captureFromWebcam(onReady: () => void): Promise<Blob | null> {
  const stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1920 }, height: { ideal: 1080 } } });
  const layer = document.createElement('div');
  layer.style.cssText = 'position:fixed;inset:0;z-index:1000;background:#000;display:flex;align-items:center;justify-content:center';
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.srcObject = stream;
  video.style.cssText = 'max-width:100%;max-height:100%;transform:scaleX(-1)';
  const button = (label: string, text: string, css: string) => {
    const b = document.createElement('button');
    b.setAttribute('aria-label', label);
    b.textContent = text;
    b.style.cssText = `position:absolute;border:0;border-radius:50%;cursor:pointer;${css}`;
    return b;
  };
  const shoot = button('지금 찍기', '', 'bottom:32px;width:96px;height:96px;background:#fff;box-shadow:0 0 0 6px #16D873');
  const close = button('촬영 취소', '✕', 'top:24px;right:24px;width:64px;height:64px;background:#1C1C1E;color:#fff;font-size:28px');
  layer.append(video, shoot, close);
  document.body.append(layer);

  return new Promise((resolve, reject) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let done = false;
    const finish = (blob: Blob | null) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      window.removeEventListener('keydown', key);
      stream.getTracks().forEach((t) => t.stop());
      layer.remove();
      resolve(blob);
    };
    const take = () => {
      if (!video.videoWidth) return;
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d')!.drawImage(video, 0, 0);
      canvas.toBlob(finish, 'image/jpeg', 0.9);
    };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') finish(null); };
    window.addEventListener('keydown', key);
    shoot.onclick = take;
    video.onclick = take;
    close.onclick = () => finish(null);
    video.play().then(() => {
      onReady();
      timer = setTimeout(take, AUTO_SHOT_MS);
    }).catch((e) => { finish(null); reject(e); });
  });
}
