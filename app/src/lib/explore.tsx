// 손가락 탐색 모드: 화면을 손가락으로 훑으면 닿은 버튼의 이름과 기능을 읽어 주고,
// 두 번 탭하면 마지막으로 읽어 준 버튼을 실행한다 (iOS VoiceOver와 같은 방식).
// 두 손가락은 가로채지 않으므로 스크롤은 두 손가락으로 한다.
// 기기의 화면 낭독기(VoiceOver/TalkBack)가 켜져 있으면 겹치지 않도록 이 모드는 쉰다.
import * as Haptics from 'expo-haptics';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useLayoutEffect,
  type ComponentRef,
  type ReactNode,
  type RefObject,
} from 'react';
import { AccessibilityInfo, Platform, View, type GestureResponderEvent } from 'react-native';

import { say } from './speech';

type Rect = { x: number; y: number; w: number; h: number };
type Target = {
  ref: RefObject<ComponentRef<typeof View> | null>;
  get: () => { label: string; hint?: string; disabled?: boolean; onActivate?: () => void };
  rect?: Rect;
};

type ExploreCtx = {
  active: boolean;
  focusedId: string | null;
  register: (id: string, t: Target) => () => void;
};

const Ctx = createContext<ExploreCtx>({ active: false, focusedId: null, register: () => () => {} });

const DOUBLE_TAP_MS = 450;
const TAP_SLOP = 12;

function pointOf(e: GestureResponderEvent) {
  const n = e.nativeEvent as GestureResponderEvent['nativeEvent'] & { clientX?: number; clientY?: number };
  // 웹은 clientX/Y가 measureInWindow와 같은 기준(뷰포트)이다
  if (Platform.OS === 'web' && n.clientX != null) return { x: n.clientX, y: n.clientY! };
  return { x: n.pageX, y: n.pageY };
}

export function ExploreProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const targets = useRef(new Map<string, Target>());
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const focusedRef = useRef<string | null>(null);
  const [screenReader, setScreenReader] = useState(false);
  const touch = useRef({ x: 0, y: 0, t: 0, moved: false });
  const lastTap = useRef(0);

  useEffect(() => {
    // 웹(react-native-web)은 화면 낭독기 여부를 알 수 없어 항상 true를 돌려주므로 기기에서만 본다
    if (Platform.OS === 'web') return;
    AccessibilityInfo.isScreenReaderEnabled().then(setScreenReader).catch(() => {});
    const sub = AccessibilityInfo.addEventListener('screenReaderChanged', setScreenReader);
    return () => sub.remove();
  }, []);

  const active = enabled && !screenReader;

  const register = useCallback((id: string, t: Target) => {
    targets.current.set(id, t);
    // 화면이 뜨자마자 첫 탭에도 찾을 수 있도록 미리 한 번 잰다
    setTimeout(() => t.ref.current?.measureInWindow((x, y, w, h) => (t.rect = { x, y, w, h })), 300);
    return () => {
      targets.current.delete(id);
      if (focusedRef.current === id) {
        focusedRef.current = null;
        setFocusedId(null);
      }
    };
  }, []);

  const measureAll = useCallback(
    () =>
      Promise.all(
        [...targets.current.values()].map(
          (t) =>
            new Promise<void>((resolve) => {
              const node = t.ref.current;
              if (!node) return resolve();
              node.measureInWindow((x, y, w, h) => {
                t.rect = { x, y, w, h };
                resolve();
              });
            }),
        ),
      ),
    [],
  );

  /** 마지막으로 잰 위치로 손가락 아래의 대상을 찾는다 (겹치면 더 작은 안쪽 것) */
  const hitAt = useCallback((x: number, y: number) => {
    let hit: string | null = null;
    let best = Infinity;
    for (const [id, t] of targets.current) {
      const r = t.rect;
      if (!r || r.w === 0 || x < r.x || x > r.x + r.w || y < r.y || y > r.y + r.h) continue;
      if (r.w * r.h < best) {
        best = r.w * r.h;
        hit = id;
      }
    }
    return hit;
  }, []);

  const focusAt = useCallback((x: number, y: number) => {
    const hit = hitAt(x, y);
    if (!hit || hit === focusedRef.current) return;
    focusedRef.current = hit;
    setFocusedId(hit);
    const info = targets.current.get(hit)!.get();
    Haptics.selectionAsync().catch(() => {});
    say([info.label + (info.disabled ? ', 지금은 쓸 수 없음' : ''), info.hint ?? '', '두 번 탭하면 실행합니다']);
  }, [hitAt]);

  const activate = useCallback((at?: { x: number; y: number }) => {
    // 두 번째 탭이 닿은 대상이 있으면 그것을, 없으면 마지막으로 읽어 준 대상을 실행한다
    const id = (at && hitAt(at.x, at.y)) || focusedRef.current;
    const info = id ? targets.current.get(id)?.get() : undefined;
    if (!info || info.disabled || !info.onActivate) return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
    info.onActivate();
  }, [hitAt]);

  const single = (e: GestureResponderEvent) => active && e.nativeEvent.touches.length <= 1;

  const handlers = active
    ? {
        onStartShouldSetResponderCapture: single,
        onMoveShouldSetResponderCapture: single,
        onResponderTerminationRequest: () => false,
        onResponderGrant: (e: GestureResponderEvent) => {
          const p = pointOf(e);
          touch.current = { ...p, t: Date.now(), moved: false };
          // 이미 잰 위치로 바로 읽고, 스크롤 등으로 바뀌었을 수 있으니 다시 재서 한 번 더 확인한다
          focusAt(p.x, p.y);
          measureAll().then(() => focusAt(p.x, p.y));
        },
        onResponderMove: (e: GestureResponderEvent) => {
          const p = pointOf(e);
          if (Math.abs(p.x - touch.current.x) > TAP_SLOP || Math.abs(p.y - touch.current.y) > TAP_SLOP) {
            touch.current.moved = true;
          }
          focusAt(p.x, p.y);
        },
        onResponderRelease: () => {
          if (touch.current.moved) return;
          const now = Date.now();
          if (now - lastTap.current < DOUBLE_TAP_MS) {
            lastTap.current = 0;
            activate(touch.current);
          } else {
            lastTap.current = now;
          }
        },
      }
    : {};

  const value = useMemo(() => ({ active, focusedId, register }), [active, focusedId, register]);
  return (
    <Ctx.Provider value={value}>
      <View style={{ flex: 1 }} {...handlers}>
        {children}
      </View>
    </Ctx.Provider>
  );
}

export const useExplore = () => useContext(Ctx);

let seq = 0;

/** 탐색 대상으로 등록한다. 반환된 ref를 감쌀 View에 붙이고, focused면 테두리를 그린다. */
export function useExploreTarget(info: {
  label: string;
  hint?: string;
  disabled?: boolean;
  onActivate?: () => void;
}) {
  const { register, focusedId, active } = useExplore();
  const ref = useRef<ComponentRef<typeof View> | null>(null);
  const id = useMemo(() => `t${++seq}`, []);
  const latest = useRef(info);
  useLayoutEffect(() => {
    latest.current = info;
  });
  useEffect(() => register(id, { ref, get: () => latest.current }), [id, register]);
  return { ref, focused: active && focusedId === id, exploring: active };
}
