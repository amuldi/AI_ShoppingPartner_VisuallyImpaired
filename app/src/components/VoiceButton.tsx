// 음성 첫 화면의 둥근 아이콘 버튼. 글은 없고, 화면 낭독기용 이름만 둔다.
import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { Platform, Pressable, StyleSheet } from 'react-native';

type Props = {
  icon: ComponentProps<typeof Ionicons>['name'];
  label: string;
  size?: number;
  color?: string;
  fill?: string;
  borderColor?: string;
  disabled?: boolean;
  onPress?: () => void;
  onPressIn?: () => void;
  onPressOut?: () => void;
};

export function VoiceButton({
  icon,
  label,
  size = 64,
  color = '#FFFFFF',
  fill = '#1C1C1E',
  borderColor = '#8E8E93',
  disabled,
  ...press
}: Props) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled}
      pressRetentionOffset={200}
      {...press}
      style={({ pressed }) => [
        styles.button,
        noSelect,
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: fill,
          borderColor,
          opacity: disabled ? 0.4 : pressed ? 0.65 : 1,
        },
      ]}
    >
      <Ionicons name={icon} size={size * 0.44} color={color} />
    </Pressable>
  );
}

const noSelect = (Platform.OS === 'web' ? { userSelect: 'none', touchAction: 'none', cursor: 'pointer' } : null) as object | null;
const styles = StyleSheet.create({
  button: { alignItems: 'center', justifyContent: 'center', borderWidth: 1.5 },
});
