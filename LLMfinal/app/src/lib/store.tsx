// 사용자 설정, 화면 설정, 영구 체형·취향 프로필, '본 옷' 목록을 기기에 저장하고 화면들이 함께 쓰도록 한다.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import type { ChatMessage, CurrentGarment, HistoryItem, Prefs, StyleSignal, UserProfile } from './types';

const PREFS_KEY = 'moti.prefs.v1';
const UI_KEY = 'moti.ui.v1';
const HISTORY_KEY = 'moti.history.v1';
const PROFILE_KEY = 'moti.profile.v1';
const SIGNALS_KEY = 'moti.signals.v1';
const MAX_HISTORY = 30;
const MAX_SIGNALS = 20;

export const DEFAULT_PREFS: Prefs = {
  budget_krw: null,
  weights: { quality: 3, price: 2, brand: 1 },
  preferred_brands: [],
  my_sizes: [],
};

export const DEFAULT_PROFILE: UserProfile = {
  onboarded: false,
  height_cm: null,
  weight_kg: null,
  body_type: null,
  preferred_styles: [],
  preferred_fabrics: [],
  avoid_notes: [],
  summary: null,
};

/** 화면·음성 설정 (서버로 보내지 않음) */
export type UiPrefs = {
  highContrast: boolean;
  /** 손가락 탐색: 닿은 버튼을 읽어 주고, 두 번 탭하면 실행 */
  explore: boolean;
};
export const DEFAULT_UI: UiPrefs = { highContrast: false, explore: false };

type Store = {
  prefs: Prefs;
  setPrefs: (p: Prefs) => void;
  ui: UiPrefs;
  setUi: (u: UiPrefs) => void;
  profile: UserProfile;
  profileHydrated: boolean;
  setProfile: (p: UserProfile) => void;
  resetProfile: () => void;
  styleSignals: StyleSignal[];
  addStyleSignal: (s: StyleSignal) => void;
  pendingProfileUpdate: UserProfile | null;
  setPendingProfileUpdate: (p: UserProfile | null) => void;
  history: HistoryItem[];
  addHistory: (item: HistoryItem) => void;
  clearHistory: () => void;
  current: CurrentGarment | null;
  setCurrent: (c: CurrentGarment | null) => void;
  chatSessionId: string;
  chatMessages: ChatMessage[];
  addChatMessage: (m: ChatMessage) => void;
  clearChatMessages: () => void;
};

const Ctx = createContext<Store | null>(null);

async function load<T extends object>(key: string, fallback: T): Promise<T> {
  try {
    const raw = await AsyncStorage.getItem(key);
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback;
  } catch {
    return fallback;
  }
}

const save = (key: string, value: unknown) => AsyncStorage.setItem(key, JSON.stringify(value)).catch(() => {});

export function StoreProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefsState] = useState<Prefs>(DEFAULT_PREFS);
  const [ui, setUiState] = useState<UiPrefs>(DEFAULT_UI);
  const [profile, setProfileState] = useState<UserProfile>(DEFAULT_PROFILE);
  const [profileHydrated, setProfileHydrated] = useState(false);
  const [styleSignals, setStyleSignals] = useState<StyleSignal[]>([]);
  const [pendingProfileUpdate, setPendingProfileUpdate] = useState<UserProfile | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [current, setCurrent] = useState<CurrentGarment | null>(null);
  const [chatSessionId, setChatSessionId] = useState(() => `moti-${Date.now()}`);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);

  useEffect(() => {
    load(PREFS_KEY, DEFAULT_PREFS).then(setPrefsState);
    load(UI_KEY, DEFAULT_UI).then(setUiState);
    load<{ items: HistoryItem[] }>(HISTORY_KEY, { items: [] }).then((h) => setHistory(h.items));
    load<{ items: StyleSignal[] }>(SIGNALS_KEY, { items: [] }).then((s) => setStyleSignals(s.items));
    load(PROFILE_KEY, DEFAULT_PROFILE).then((p) => {
      setProfileState(p);
      setProfileHydrated(true);
    });
  }, []);

  const setPrefs = useCallback((p: Prefs) => {
    setPrefsState(p);
    save(PREFS_KEY, p);
  }, []);

  const setUi = useCallback((u: UiPrefs) => {
    setUiState(u);
    save(UI_KEY, u);
  }, []);

  const setProfile = useCallback((p: UserProfile) => {
    setProfileState(p);
    save(PROFILE_KEY, p);
  }, []);

  const resetProfile = useCallback(() => {
    setProfileState(DEFAULT_PROFILE);
    setStyleSignals([]);
    setPendingProfileUpdate(null);
    save(PROFILE_KEY, DEFAULT_PROFILE);
    save(SIGNALS_KEY, { items: [] });
  }, []);

  const addStyleSignal = useCallback((s: StyleSignal) => {
    setStyleSignals((prev) => {
      const next = [...prev, s].slice(-MAX_SIGNALS);
      save(SIGNALS_KEY, { items: next });
      return next;
    });
  }, []);

  const addHistory = useCallback((item: HistoryItem) => {
    setHistory((prev) => {
      const next = [item, ...prev].slice(0, MAX_HISTORY);
      save(HISTORY_KEY, { items: next });
      return next;
    });
  }, []);

  const clearHistory = useCallback(() => {
    setHistory([]);
    save(HISTORY_KEY, { items: [] });
  }, []);

  const addChatMessage = useCallback((m: ChatMessage) => {
    setChatMessages((prev) => [...prev, m]);
  }, []);

  const clearChatMessages = useCallback(() => {
    setChatMessages([]);
    setChatSessionId(`moti-${Date.now()}`);
  }, []);

  const value = useMemo(
    () => ({
      prefs, setPrefs, ui, setUi,
      profile, profileHydrated, setProfile, resetProfile,
      styleSignals, addStyleSignal, pendingProfileUpdate, setPendingProfileUpdate,
      history, addHistory, clearHistory,
      current, setCurrent, chatSessionId, chatMessages, addChatMessage, clearChatMessages,
    }),
    [
      prefs, setPrefs, ui, setUi,
      profile, profileHydrated, setProfile, resetProfile,
      styleSignals, addStyleSignal, pendingProfileUpdate,
      history, addHistory, clearHistory,
      current, chatSessionId, chatMessages, addChatMessage, clearChatMessages,
    ],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStore(): Store {
  const s = useContext(Ctx);
  if (!s) throw new Error('StoreProvider가 없습니다');
  return s;
}
