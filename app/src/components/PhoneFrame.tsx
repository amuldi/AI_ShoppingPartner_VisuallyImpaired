// 넓은 화면(PC 브라우저)에서 앱을 아이폰 모양 프레임 안에 그린다. 발표 시연·녹화용.
// 폰(iOS/Android)이나 좁은 브라우저에서는 프레임 없이 그대로 보여 준다.
import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState, type ReactNode } from 'react';
import { Platform, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { useTheme } from '@/lib/theme';

const W = 393; // iPhone 15/16 논리 해상도
const H = 852;
const BEZEL = 12;
export const STATUS_H = 54;

function clock() {
  const d = new Date();
  return `${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`;
}

export function PhoneFrame({ children, dark: forceDark }: { children: ReactNode; dark?: boolean }) {
  const c = useTheme();
  const { width, height } = useWindowDimensions();
  const [time, setTime] = useState(clock);
  useEffect(() => {
    const t = setInterval(() => setTime(clock()), 30_000);
    return () => clearInterval(t);
  }, []);

  if (Platform.OS !== 'web' || width < 700) return <>{children}</>;

  // 창 높이에 맞춰 프레임 전체를 줄인다 (글씨 비율은 그대로)
  const scale = Math.min(1, (height - 32) / (H + BEZEL * 2));
  const dark = forceDark || c.bg === '#000000';
  const ink = dark ? '#FFFFFF' : '#111418';
  return (
    <View style={styles.stage}>
      <View style={[styles.device, { transform: [{ scale }] }]}>
        <View style={[styles.screen, { backgroundColor: forceDark ? '#000000' : c.bg }]}>
          <View style={styles.status} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            <Text style={[styles.time, { color: ink }]}>{time}</Text>
            <View style={styles.island} />
            <View style={styles.icons}>
              <Ionicons name="cellular" size={17} color={ink} />
              <Ionicons name="wifi" size={17} color={ink} />
              <Ionicons name="battery-full" size={24} color={ink} />
            </View>
          </View>
          <View style={styles.app}>{children}</View>
          <View pointerEvents="none" style={[styles.homeBar, { backgroundColor: ink }]} />
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: '#D9DEE5' },
  device: {
    width: W + BEZEL * 2,
    height: H + BEZEL * 2,
    borderRadius: 64,
    padding: BEZEL,
    backgroundColor: '#14161A',
    shadowColor: '#000',
    shadowOpacity: 0.28,
    shadowRadius: 40,
    shadowOffset: { width: 0, height: 24 },
  },
  screen: { flex: 1, borderRadius: 52, overflow: 'hidden' },
  status: { height: STATUS_H, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 30 },
  time: { fontSize: 17, fontWeight: '700', width: 70 },
  island: { width: 124, height: 36, borderRadius: 18, backgroundColor: '#000' },
  icons: { flexDirection: 'row', alignItems: 'center', gap: 5, width: 70, justifyContent: 'flex-end' },
  app: { flex: 1 },
  homeBar: { position: 'absolute', bottom: 8, alignSelf: 'center', width: 134, height: 5, borderRadius: 3, opacity: 0.85 },
});
