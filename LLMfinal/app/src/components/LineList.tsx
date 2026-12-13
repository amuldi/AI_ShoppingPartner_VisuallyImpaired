import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View } from 'react-native';

import { font, useTheme } from '@/lib/theme';
import type { Line, LineSource } from '@/lib/types';

// 안내 문장마다 출처를 붙여 택의 사실, AI 판단, 코드 계산, 검색 결과를 구분한다.
export const SOURCE_LABEL: Record<LineSource, string> = { tag: '택', ai: 'AI 판단', calc: '계산', search: '검색' };

export function SourceChip({ source }: { source: LineSource }) {
  const c = useTheme();
  const { bg, fg } = c.chip[source];
  return (
    <View style={[styles.chip, { backgroundColor: bg, borderColor: c.border }]}>
      <Text style={[styles.chipText, { color: fg }]}>{SOURCE_LABEL[source]}</Text>
    </View>
  );
}

export function LineList({ lines, showSource = true }: { lines: Line[]; showSource?: boolean }) {
  const c = useTheme();
  return (
    <View style={styles.list}>
      {lines.map((l, i) => {
        const color = l.kind === 'pro' ? c.good : l.kind === 'con' ? c.danger : c.text;
        const icon = l.kind === 'pro' ? 'checkmark-circle' : l.kind === 'con' ? 'alert-circle' : null;
        return (
          <View key={i} style={[styles.item, i > 0 && { borderTopColor: c.line, borderTopWidth: 1 }]} accessible
            accessibilityLabel={`${SOURCE_LABEL[l.source]}. ${l.text}`}>
            {showSource && <SourceChip source={l.source} />}
            <View style={styles.textRow}>
              {icon && <Ionicons name={icon} size={26} color={color} style={styles.icon} />}
              <Text style={[styles.text, { color }]}>{l.text}</Text>
            </View>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { gap: 0 },
  item: { gap: 8, paddingVertical: 14 },
  chip: { alignSelf: 'flex-start', borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 3 },
  chipText: { fontSize: 17, fontWeight: '700' },
  textRow: { flexDirection: 'row', gap: 8, alignItems: 'flex-start' },
  icon: { marginTop: 4 },
  text: { flex: 1, fontSize: font.body, lineHeight: 34, fontWeight: '500' },
});
