import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { StyleSheet, Text, View, type StyleProp, type TextStyle, type ViewStyle } from 'react-native';

import { font, radius, useTheme } from '@/lib/theme';

import { Touchable } from './Touchable';

type Props = {
  label: string;
  hint?: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'ghost';
  icon?: ComponentProps<typeof Ionicons>['name'];
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  labelStyle?: StyleProp<TextStyle>;
};

/** 알약 모양의 큰 버튼 */
export function BigButton({ label, hint, onPress, variant = 'primary', icon, disabled, style, labelStyle }: Props) {
  const c = useTheme();
  // iOS 버튼 3종: 채운 파랑 / 연한 회색 채움(파란 글씨) / 글자만
  const bg = variant === 'primary' ? c.primary : variant === 'secondary' ? c.surface : 'transparent';
  const fg = variant === 'primary' ? c.onPrimary : variant === 'secondary' ? c.text : c.primary;
  return (
    <Touchable label={label} hint={hint} onPress={onPress} disabled={disabled}
      style={[styles.base, { backgroundColor: bg, borderColor: c.border }, variant === 'secondary' && styles.outlined, disabled && { opacity: 0.45 }, style]}>
      <View style={styles.row}>
        {icon && <Ionicons name={icon} size={26} color={fg} />}
        <Text style={[styles.label, { color: fg }, labelStyle]}>{label}</Text>
      </View>
    </Touchable>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: 68,
    borderRadius: radius.tile,
    paddingHorizontal: 24,
    paddingVertical: 14,
    alignItems: 'center',
    justifyContent: 'center',
  },
  outlined: { borderWidth: 1.5 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  label: { fontSize: font.button - 2, fontWeight: '700', textAlign: 'center', flexShrink: 1 },
});
