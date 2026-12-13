import * as Haptics from 'expo-haptics';
import type { ReactNode } from 'react';
import { Platform, Pressable, StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { useExploreTarget } from '@/lib/explore';
import { useTheme } from '@/lib/theme';

type Props = {
  /** 화면 낭독기와 손가락 탐색이 읽는 이름 */
  label: string;
  /** 누르면 무엇이 되는지 */
  hint?: string;
  onPress: () => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  pressedStyle?: StyleProp<ViewStyle>;
  role?: 'button' | 'link' | 'switch' | 'tab';
  selected?: boolean;
  /** 감싸는 칸이 남은 폭을 채우게 할 때 (가로 배치 타일 등) */
  grow?: boolean;
  children: ReactNode;
};

/** 누를 수 있는 모든 요소의 바탕. 손가락 탐색 대상으로 등록되고, 탐색 중이면 초점 테두리를 그린다. */
export function Touchable({ label, hint, onPress, disabled, style, pressedStyle, role = 'button', selected, grow, children }: Props) {
  const c = useTheme();
  const { ref, focused, exploring } = useExploreTarget({ label, hint, disabled, onActivate: onPress });
  return (
    <View ref={ref} collapsable={false} style={[styles.wrap, grow && { flex: 1 }]}>
      <Pressable
        accessibilityRole={role}
        accessibilityLabel={label}
        accessibilityHint={hint}
        accessibilityState={{ disabled, selected }}
        disabled={disabled}
        // 손가락 탐색 중에는 한 번 탭으로 실행하지 않는다 (탐색의 두 번 탭으로만 실행).
        // 웹은 클릭 이벤트가 탐색의 터치 가로채기와 별개로 들어오므로 여기서 막아야 한다.
        onPress={exploring ? undefined : () => {
          Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
          onPress();
        }}
        style={({ pressed }) => [noSelect, style, (pressed || disabled) && { opacity: 0.65 }, pressed && pressedStyle]}
      >
        {children}
      </Pressable>
      {focused && <View pointerEvents="none" style={[styles.ring, { borderColor: c.focus }]} />}
    </View>
  );
}

// 웹에서 두 번 탭할 때 글자가 선택(반전)되지 않게
const noSelect = (Platform.OS === 'web' ? { userSelect: 'none' } : null) as ViewStyle | null;

const styles = StyleSheet.create({
  wrap: { position: 'relative' },
  ring: { position: 'absolute', top: -6, left: -6, right: -6, bottom: -6, borderWidth: 5, borderRadius: 34 },
});
