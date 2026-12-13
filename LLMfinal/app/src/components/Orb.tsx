// 화면 가운데의 입자 구. 상태에 따라 움직임이 달라져 글 없이도 지금 무엇을 하는지 알 수 있다.
import { useEffect, useRef, useState } from 'react';
import { Animated, Platform, StyleSheet, View } from 'react-native';

export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking';

// 상태별 [회전 속도, 크기, 떨림, 색(RGB)]
const LOOK: Record<OrbState, [number, number, number, string]> = {
  idle: [0.12, 1, 0.006, '255,255,255'],
  listening: [0.35, 1.18, 0.05, '22,216,115'],
  thinking: [1.7, 0.86, 0.012, '255,212,0'],
  speaking: [0.3, 1.04, 0.07, '255,255,255'],
};

function WebOrb({ state, size }: { state: OrbState; size: number }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const target = useRef(state);
  useEffect(() => { target.current = state; }, [state]);
  useEffect(() => {
    const canvas = ref.current;
    const g = canvas?.getContext('2d');
    if (!canvas || !g) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = canvas.height = size * dpr;
    g.scale(dpr, dpr);
    // 위아래 극에 점이 모이는 구
    const dots = Array.from({ length: 5200 }, (_, i) => ({
      // 5개 중 1개는 두 극 가까이에 몰아 둔다
      lat: i % 5 === 0 ? (i % 10 === 0 ? 0 : Math.PI) + (i % 10 === 0 ? 1 : -1) * Math.random() ** 1.6 * 0.75 : Math.acos(1 - 2 * Math.random()),
      lon: Math.random() * Math.PI * 2,
      s: Math.random() < 0.08 ? 2.2 : 1.3,
      p: Math.random() * Math.PI * 2,
    }));
    let angle = 0, speed = 0.12, scale = 1, jitter = 0.006, last = performance.now(), frame = 0;
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const [v, k, j, rgb] = LOOK[target.current];
      speed += (v - speed) * 0.06;
      scale += (k - scale) * 0.08;
      jitter += (j - jitter) * 0.08;
      if (!still) angle += speed * dt;
      const t = now / 1000;
      const beat = target.current === 'speaking' ? Math.sin(t * 9) * 0.035 + Math.sin(t * 5.3) * 0.025 : Math.sin(t * 1.4) * 0.012;
      const R = size * 0.36 * (scale + (still ? 0 : beat));
      g.clearRect(0, 0, size, size);
      for (const d of dots) {
        const r = R * (1 + (still ? 0 : Math.sin(t * 6 + d.p * 3 + d.lat * 5) * jitter));
        const x = Math.sin(d.lat) * Math.cos(d.lon + angle);
        const z = Math.sin(d.lat) * Math.sin(d.lon + angle);
        const y = Math.cos(d.lat);
        const edge = 1 - Math.abs(z) * 0.65;
        g.fillStyle = `rgba(${rgb},${Math.min(1, 0.3 + edge * 0.55 + Math.abs(y) * 0.35)})`;
        g.fillRect(size / 2 + x * r, size / 2 + y * r, d.s, d.s);
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [size]);
  return <canvas ref={ref} style={{ width: size, height: size }} aria-hidden />;
}

// 휴대폰: 캔버스가 없어 점으로 그린 구가 커지고 작아진다
const NATIVE_DOTS = Array.from({ length: 260 }, (_, i) => {
  const y = 1 - (2 * (i + 0.5)) / 260;
  const a = i * 2.399963;
  return { x: Math.sqrt(1 - y * y) * Math.cos(a), y, o: 0.35 + 0.65 * Math.abs(y) };
});

function NativeOrb({ state, size }: { state: OrbState; size: number }) {
  const [pulse] = useState(() => new Animated.Value(0));
  useEffect(() => {
    const ms = state === 'idle' ? 1800 : state === 'thinking' ? 350 : 520;
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 1, duration: ms, useNativeDriver: true }),
      Animated.timing(pulse, { toValue: 0, duration: ms, useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [state, pulse]);
  const [, k, , rgb] = LOOK[state];
  const R = size * 0.36;
  return (
    <Animated.View style={{ width: size, height: size, transform: [{ scale: pulse.interpolate({ inputRange: [0, 1], outputRange: [k * 0.96, k * 1.05] }) }] }}>
      {NATIVE_DOTS.map((d, i) => (
        <View key={i} style={[styles.dot, { left: size / 2 + d.x * R, top: size / 2 + d.y * R, opacity: d.o, backgroundColor: `rgb(${rgb})` }]} />
      ))}
    </Animated.View>
  );
}

export function Orb(props: { state: OrbState; size: number }) {
  return Platform.OS === 'web' ? <WebOrb {...props} /> : <NativeOrb {...props} />;
}

const styles = StyleSheet.create({ dot: { position: 'absolute', width: 3, height: 3, borderRadius: 2 } });
