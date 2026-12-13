import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { font, useTheme } from '@/lib/theme';

/** 화면 공통 틀: 머리말 + 스크롤 본문 */
export function Screen({ title, subtitle, right, children }: { title: string; subtitle?: string; right?: ReactNode; children: ReactNode }) {
  const c = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: c.bg }}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={[styles.content, { paddingTop: insets.top + 12, paddingBottom: insets.bottom + 48 }]}
    >
      <View style={styles.header}>
        <View style={{ flex: 1, gap: 2 }}>
          {subtitle && <Text style={[styles.subtitle, { color: c.sub }]}>{subtitle}</Text>}
          <Text accessibilityRole="header" style={[styles.title, { color: c.text }]}>{title}</Text>
        </View>
        {right}
      </View>
      {children}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 20, gap: 16, width: '100%', maxWidth: 560, alignSelf: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 64 },
  subtitle: { fontSize: 17, fontWeight: '600' },
  title: { fontSize: font.title + 4, fontWeight: '900', lineHeight: 42, letterSpacing: -1 },
});
