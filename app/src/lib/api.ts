import { Platform } from 'react-native';

import type { ChatResponse, EvaluateResponse, ExtractResponse, HistoryItem, Prefs, TagInfo } from './types';

// 폰에서 노트북 서버에 접속하므로 localhost가 아니라 노트북의 LAN IP를 쓴다. (app/.env)
// 웹(Chrome 시연)에서는 페이지를 연 주소의 호스트로 서버를 찾는다. 노트북 IP가 바뀌어도 끊기지 않는다.
// 휴대폰(Expo Go)은 .env의 EXPO_PUBLIC_API_URL(노트북 IP)을 쓴다.
export const API_URL =
  Platform.OS === 'web' && typeof window !== 'undefined'
    ? `${window.location.protocol}//${window.location.hostname}:8010`
    : process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8010';

async function request<T>(path: string, init: RequestInit, timeoutMs: number, cancel?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  if (cancel?.aborted) controller.abort();
  cancel?.addEventListener('abort', () => controller.abort());
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_URL}${path}`, { ...init, signal: controller.signal });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(body?.detail ?? `서버 오류 (${res.status})`);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

export async function extractTag(
  uri: string,
  mimeType?: string | null,
  file?: Blob | null,
  cancel?: AbortSignal,
): Promise<ExtractResponse> {
  const form = new FormData();
  if (Platform.OS === 'web') {
    // 웹은 실제 파일(Blob)을 보내야 한다
    const blob = file ?? (await (await fetch(uri)).blob());
    form.append('image', blob, 'tag.jpg');
  } else {
    // React Native의 FormData는 { uri, name, type } 객체로 파일을 보낸다.
    form.append('image', { uri, name: 'tag.jpg', type: mimeType ?? 'image/jpeg' } as unknown as Blob);
  }
  return request('/api/tags/extract', { method: 'POST', body: form }, 90_000, cancel);
}

export function evaluateTag(tag: TagInfo, prefs: Prefs, cancel?: AbortSignal): Promise<EvaluateResponse> {
  return request(
    '/api/evaluate',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tag, prefs }) },
    90_000,
    cancel,
  );
}

export function sendChat(params: {
  session_id: string;
  message: string;
  prefs: Prefs;
  current_tag: TagInfo | null;
  current_evaluation: EvaluateResponse | null;
  history: HistoryItem[];
}, cancel?: AbortSignal): Promise<ChatResponse> {
  return request(
    '/api/chat',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(params) },
    90_000,
    cancel,
  );
}

export function clearChatSession(sessionId: string): Promise<{ ok: boolean }> {
  return request(`/api/chat/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }, 15_000);
}
