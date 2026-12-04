// 대화 기록. 화면에 글로 남기지 않고 음성으로만 다시 듣는다.
// 웹: 사용자의 녹음(Blob)을 IndexedDB에 저장. 답변은 안내 음성으로 다시 읽을 문장을 함께 둔다.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';

export type VoiceEntry = { id: number; kind: 'talk' | 'scan'; audio: Blob | null; reply: string[] };

const NAME = 'moti.voice.v1';
const MAX = 100;
const web = Platform.OS === 'web';

function db(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(NAME, 1);
    r.onupgradeneeded = () => r.result.createObjectStore('log', { keyPath: 'id' });
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function run<T>(mode: IDBTransactionMode, op: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const d = await db();
  return new Promise((resolve, reject) => {
    const tx = d.transaction('log', mode);
    const req = op(tx.objectStore('log'));
    tx.oncomplete = () => { d.close(); resolve(req.result); };
    tx.onerror = () => { d.close(); reject(tx.error); };
  });
}

/** 최신 기록이 앞에 온다 */
export async function loadLog(): Promise<VoiceEntry[]> {
  if (!web) return JSON.parse((await AsyncStorage.getItem(NAME)) ?? '[]');
  const all = await run<VoiceEntry[]>('readonly', (s) => s.getAll());
  return all.sort((a, b) => b.id - a.id);
}

export async function addLog(entry: VoiceEntry): Promise<void> {
  if (!web) {
    const next = [{ ...entry, audio: null }, ...(await loadLog())].slice(0, MAX);
    return AsyncStorage.setItem(NAME, JSON.stringify(next));
  }
  await run('readwrite', (s) => s.put(entry));
  const old = (await loadLog()).slice(MAX);
  for (const e of old) await run('readwrite', (s) => s.delete(e.id));
}

export async function clearLog(): Promise<void> {
  if (!web) return AsyncStorage.removeItem(NAME);
  await run('readwrite', (s) => s.clear());
}
