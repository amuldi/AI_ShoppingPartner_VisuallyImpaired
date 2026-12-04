import { Stack, usePathname } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { View } from 'react-native';

import { PhoneFrame } from '@/components/PhoneFrame';
import { ExploreProvider } from '@/lib/explore';
import { initSpeech } from '@/lib/speech';
import { StoreProvider, useStore } from '@/lib/store';
import { useTheme } from '@/lib/theme';

function Shell() {
  const { ui } = useStore();
  const c = useTheme();
  // 음성 첫 화면은 자체 제스처를 쓰므로 손가락 탐색을 끈다
  const voice = usePathname() === '/';
  useEffect(() => {
    initSpeech();
  }, []);
  return (
    <PhoneFrame dark>
      <ExploreProvider enabled={ui.explore && !voice}>
        <View style={{ flex: 1, backgroundColor: c.bg }}>
          <StatusBar style="light" />
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: c.bg }, animation: 'fade' }} />
        </View>
      </ExploreProvider>
    </PhoneFrame>
  );
}

export default function RootLayout() {
  return (
    <StoreProvider>
      <Shell />
    </StoreProvider>
  );
}
