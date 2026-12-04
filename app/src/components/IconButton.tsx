import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { StyleSheet } from 'react-native';

import { useTheme } from '@/lib/theme';

import { Touchable } from './Touchable';

/** 머리말 오른쪽의 둥근 아이콘 버튼 (최소 64px) */
export function IconButton({ icon, label, hint, onPress, active }: {
  icon: ComponentProps<typeof Ionicons>['name'];
  label: string;
  hint?: string;
  onPress: () => void;
  active?: boolean;
}) {
  const c = useTheme();
  return (
    <Touchable label={label} hint={hint} onPress={onPress}
      style={[styles.btn, { backgroundColor: active ? c.primary : c.surface, borderColor: c.border }]}>
      <Ionicons name={icon} size={26} color={active ? c.onPrimary : c.primary} />
    </Touchable>
  );
}

const styles = StyleSheet.create({
  btn: {
    width: 60,
    height: 60,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1.5,
  },
});
