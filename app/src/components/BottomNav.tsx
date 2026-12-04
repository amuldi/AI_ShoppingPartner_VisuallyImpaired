import Ionicons from '@expo/vector-icons/Ionicons';
import { router, usePathname } from 'expo-router';
import type { ComponentProps } from 'react';
import { Platform, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useTheme } from '@/lib/theme';

import { Touchable } from './Touchable';

type Item = { path: '/' | '/history' | '/chat' | '/settings'; label: string; hint: string; icon: ComponentProps<typeof Ionicons>['name'] };

const ITEMS: Item[] = [
  { path: '/', label: '홈', hint: '택을 찍는 첫 화면으로 갑니다.', icon: 'home' },
  { path: '/history', label: '본 옷', hint: '지금까지 본 옷을 점수순으로 봅니다.', icon: 'shirt' },
  { path: '/chat', label: '질문', hint: '음성이나 글로 AI 도우미에게 물어봅니다.', icon: 'chatbubbles' },
  { path: '/settings', label: '설정', hint: '예산, 중요도, 화면과 음성을 정합니다.', icon: 'settings' },
];

export const NAV_HEIGHT = 96;

/** 화면 아래 고정 탭바. 모든 탭에 아이콘과 이름을 함께 보여 주고, 선택된 탭은 채운 아이콘과 초록 점으로 표시 */
export function BottomNav() {
  const c = useTheme();
  const path = usePathname();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bar, { backgroundColor: c.nav.bg, borderColor: c.nav.border, paddingBottom: Math.max(insets.bottom, Platform.OS === 'web' ? 24 : 10) }]}>
      {ITEMS.map((it) => {
        const active = path === it.path;
        const color = active ? c.nav.activeFg : c.nav.fg;
        return (
          <Touchable key={it.path} role="tab" selected={active} grow label={`${it.label} 탭${active ? ', 선택됨' : ''}`} hint={it.hint}
            onPress={() => !active && router.replace(it.path)} style={styles.item}>
            <Ionicons name={active ? it.icon : (`${it.icon}-outline` as Item['icon'])} size={27} color={color} />
            <Text style={[styles.label, { color, fontWeight: active ? '800' : '600' }]}>{it.label}</Text>
            <View style={[styles.dot, active && { backgroundColor: c.mark, borderColor: c.border }]} />
          </Touchable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { position: 'absolute', left: 0, right: 0, bottom: 0, flexDirection: 'row', paddingTop: 8, paddingHorizontal: 12, borderTopWidth: 1.5 },
  item: { flex: 1, minHeight: 64, alignItems: 'center', justifyContent: 'center', gap: 2 },
  label: { fontSize: 15 },
  dot: { width: 9, height: 9, borderRadius: 5, borderWidth: 1, borderColor: 'transparent' },
});
