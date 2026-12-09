import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, Text, TextInput, View, type KeyboardTypeOptions } from 'react-native';

import { BigButton } from '@/components/BigButton';
import { Card } from '@/components/Card';
import { Screen } from '@/components/Screen';
import { Touchable } from '@/components/Touchable';
import { useExploreTarget } from '@/lib/explore';
import { clearChatSession } from '@/lib/api';
import { say, usingNaturalVoice } from '@/lib/speech';
import { DEFAULT_PREFS, useStore } from '@/lib/store';
import { font, radius, useTheme } from '@/lib/theme';
import { clearLog } from '@/lib/voiceLog';
import type { Weights } from '@/lib/types';

const WEIGHT_LABEL: Record<keyof Weights, string> = { quality: '품질', price: '가격', brand: '브랜드' };
const toList = (s: string) => s.split(',').map((x) => x.trim()).filter(Boolean);

/** 손가락 탐색으로 찾을 수 있는 입력창 (두 번 탭하면 입력 시작) */
function Field({ label, value, onChange, example, keyboardType, caps }: {
  label: string; value: string; onChange: (v: string) => void; example: string;
  keyboardType?: KeyboardTypeOptions; caps?: 'none' | 'characters';
}) {
  const c = useTheme();
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const { ref, focused } = useExploreTarget({
    label: `${label} 입력칸, ${value ? `지금 값 ${value}` : '비어 있음'}`,
    hint: '두 번 탭하면 입력할 수 있습니다.',
    onActivate: () => input.current?.focus(),
  });
  return (
    <View style={{ gap: 8 }}>
      <Text style={[styles.label, { color: c.text }]}>{label}</Text>
      <Text style={[styles.example, { color: c.sub }]}>{example}</Text>
      <View ref={ref} collapsable={false}>
        <TextInput ref={input} value={value} onChangeText={onChange}
          keyboardType={keyboardType} autoCapitalize={caps ?? 'none'} accessibilityLabel={label}
          style={[styles.input, { color: c.text, backgroundColor: c.surfaceAlt, borderColor: focused ? c.focus : c.border }]} />
      </View>
    </View>
  );
}

function Toggle({ label, hint, value, onChange }: { label: string; hint: string; value: boolean; onChange: (v: boolean) => void }) {
  const c = useTheme();
  return (
    <Touchable role="switch" selected={value} label={`${label}, ${value ? '켜짐' : '꺼짐'}`} hint={hint} onPress={() => onChange(!value)}
      style={[styles.toggle, { backgroundColor: c.surfaceAlt, borderColor: c.border }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[styles.toggleLabel, { color: c.text }]}>{label}</Text>
        <Text style={[styles.toggleHint, { color: c.sub }]}>{hint}</Text>
      </View>
      <View style={[styles.track, { backgroundColor: value ? c.toggle : '#D1D1D6' }]}>
        <View style={[styles.knob, { backgroundColor: c.bg === '#000000' && value ? '#000000' : '#FFFFFF', alignSelf: value ? 'flex-end' : 'flex-start' }]} />
      </View>
    </Touchable>
  );
}

export default function SettingsScreen() {
  const c = useTheme();
  const { prefs, setPrefs, ui, setUi, profile, resetProfile, clearHistory, clearChatMessages, setCurrent, chatSessionId } = useStore();
  // 바꾸는 즉시 저장한다. 입력 중인 글자는 draft에 두고, 건드리지 않은 칸은 저장된 값을 보여 준다
  const [draft, setDraft] = useState<{ budget?: string; brands?: string; sizes?: string }>({});
  const [confirming, setConfirming] = useState(false);
  const confirmTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const budget = draft.budget ?? (prefs.budget_krw ? String(prefs.budget_krw) : '');
  const brands = draft.brands ?? prefs.preferred_brands.join(', ');
  const sizes = draft.sizes ?? prefs.my_sizes.join(', ');
  const weights = prefs.weights;
  useEffect(() => () => { if (confirmTimer.current) clearTimeout(confirmTimer.current); }, []);

  function setBudget(v: string) {
    setDraft({ ...draft, budget: v });
    const amount = parseInt(v.replace(/[^0-9]/g, ''), 10);
    setPrefs({ ...prefs, budget_krw: Number.isFinite(amount) && amount > 0 ? amount : null });
  }
  function setBrands(v: string) {
    setDraft({ ...draft, brands: v });
    setPrefs({ ...prefs, preferred_brands: toList(v) });
  }
  function setSizes(v: string) {
    setDraft({ ...draft, sizes: v });
    setPrefs({ ...prefs, my_sizes: toList(v) });
  }

  function step(key: keyof Weights, delta: number) {
    const v = Math.max(0, Math.min(5, weights[key] + delta));
    setPrefs({ ...prefs, weights: { ...weights, [key]: v } });
    say([`${WEIGHT_LABEL[key]} 중요도 ${v}`]);
  }

  function reset() {
    setDraft({});
    setPrefs(DEFAULT_PREFS);
    say(['기본값으로 돌렸습니다']);
  }

  function erase() {
    if (confirmTimer.current) clearTimeout(confirmTimer.current);
    if (!confirming) {
      setConfirming(true);
      confirmTimer.current = setTimeout(() => setConfirming(false), 8000);
      return say(['지우면 되돌릴 수 없습니다. 지우려면 같은 버튼을 한 번 더 눌러 주세요']);
    }
    setConfirming(false);
    clearHistory();
    setCurrent(null);
    clearChatSession(chatSessionId).catch(() => {});
    clearChatMessages();
    clearLog().then(() => say(['음성 기록을 모두 지웠습니다']), () => say(['기록을 지우지 못했습니다']));
  }

  return (
    <Screen subtitle="쇼핑 기준과 화면" title="설정"
      right={
        <Touchable label="음성 화면으로 돌아가기" hint="첫 화면으로 갑니다." onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
          style={[styles.stepBtn, { borderColor: c.border, backgroundColor: c.surface }]}>
          <Ionicons name="close" size={34} color={c.text} />
        </Touchable>
      }>
      <Card>
        <Text style={[styles.cardTitle, { color: c.text }]}>기억된 내 체형·취향</Text>
        <Text style={[styles.example, { color: profile.onboarded ? c.text : c.sub, lineHeight: 26 }]}>
          {profile.onboarded && profile.summary
            ? profile.summary
            : '아직 등록되지 않았어요. 첫 화면에서 마이크로 키·체형과 좋아하는 옷 스타일을 말씀해 주세요.'}
        </Text>
        {profile.onboarded && (
          <BigButton
            label="체형·취향 초기화"
            icon="person-remove-outline"
            variant="ghost"
            hint="저장된 신체 정보와 취향 기록을 지우고 처음부터 다시 등록합니다."
            onPress={() => {
              resetProfile();
              say(['저장된 체형과 취향 정보를 지웠습니다. 첫 화면에서 다시 말씀해 주세요']);
            }}
          />
        )}
      </Card>

      <Card>
        <Text style={[styles.cardTitle, { color: c.text }]}>쇼핑 기준 (바로 저장)</Text>
        <Field label="예산 (원)" value={budget} onChange={setBudget} example="예: 100000" keyboardType="number-pad" />
        <Field label="선호 브랜드 (쉼표로 구분)" value={brands} onChange={setBrands} example="예: 유니클로, Columbia" />
        <Field label="내 사이즈 (쉼표로 구분)" value={sizes} onChange={setSizes} example="예: 100, L" caps="characters" />
      </Card>

      <Card>
        <Text style={[styles.cardTitle, { color: c.text }]}>중요도 (0~5)</Text>
        {(Object.keys(WEIGHT_LABEL) as (keyof Weights)[]).map((key) => (
          <View key={key} style={styles.weightRow}>
            <Touchable label={`${WEIGHT_LABEL[key]} 중요도 낮추기`} hint={`지금 ${weights[key]}`} onPress={() => step(key, -1)}
              style={[styles.stepBtn, { borderColor: c.border, backgroundColor: c.surface }]}>
              <Ionicons name="remove" size={32} color={c.text} />
            </Touchable>
            <View style={{ flex: 1, alignItems: 'center' }}>
              <Text style={[styles.weightName, { color: c.sub }]}>{WEIGHT_LABEL[key]}</Text>
              <Text style={[styles.weightValue, { color: c.text }]}>{weights[key]}</Text>
            </View>
            <Touchable label={`${WEIGHT_LABEL[key]} 중요도 높이기`} hint={`지금 ${weights[key]}`} onPress={() => step(key, 1)}
              style={[styles.stepBtn, { borderColor: c.primary, backgroundColor: c.primary }]}>
              <Ionicons name="add" size={32} color={c.onPrimary} />
            </Touchable>
          </View>
        ))}
      </Card>

      <Card>
        <Text style={[styles.cardTitle, { color: c.text }]}>화면과 음성</Text>
        <Toggle label="손가락 탐색" hint="화면을 훑으면 버튼을 읽고, 두 번 탭하면 실행" value={ui.explore}
          onChange={(v) => { setUi({ ...ui, explore: v }); say([v ? '손가락 탐색을 켰습니다' : '손가락 탐색을 껐습니다']); }} />
        <Toggle label="고대비 화면" hint="검정 바탕에 노란 강조색" value={ui.highContrast}
          onChange={(v) => { setUi({ ...ui, highContrast: v }); say([v ? '고대비 화면을 켰습니다' : '기본 화면으로 바꿨습니다']); }} />
        <BigButton label="목소리 들어 보기" icon="volume-high" variant="secondary"
          hint="지금 쓰는 안내 목소리로 예시 문장을 읽어 줍니다."
          onPress={() => say([usingNaturalVoice()
            ? '안녕하세요. 자연스러운 목소리로 안내해 드릴게요. 추천 점수 85점입니다.'
            : '안녕하세요. 지금은 기기 목소리로 안내합니다. 서버 연결이 확인되면 자연스러운 목소리로 바뀝니다.'])} />
      </Card>

      <BigButton label={confirming ? '한 번 더 누르면 삭제' : '음성 기록 지우기'} icon="trash" variant="secondary"
        hint="저장된 녹음, 본 옷, 대화 기억을 모두 지웁니다. 두 번 눌러야 지워집니다." onPress={erase} />

      <BigButton label="기본값으로" icon="refresh" variant="ghost" hint="쇼핑 기준을 처음 상태로 돌립니다." onPress={reset} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  cardTitle: { fontSize: font.button, fontWeight: '700', letterSpacing: -0.3 },
  label: { fontSize: font.small, fontWeight: '600' },
  example: { fontSize: 17 },
  input: { fontSize: font.body, borderWidth: 2, borderRadius: radius.tile, paddingHorizontal: 18, paddingVertical: 14, minHeight: 64 },
  weightRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  stepBtn: { width: 68, height: 68, borderRadius: 16, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
  weightName: { fontSize: font.small, fontWeight: '700' },
  weightValue: { fontSize: 40, fontWeight: '700' },
  toggle: { flexDirection: 'row', alignItems: 'center', gap: 14, padding: 18, borderRadius: radius.tile, borderWidth: 1, minHeight: 88 },
  toggleLabel: { fontSize: font.body, fontWeight: '600' },
  toggleHint: { fontSize: 18, lineHeight: 26 },
  track: { width: 68, height: 40, borderRadius: 20, padding: 3, justifyContent: 'center' },
  knob: { width: 34, height: 34, borderRadius: 17, shadowColor: '#000', shadowOpacity: 0.15, shadowRadius: 4, shadowOffset: { width: 0, height: 2 } },
});
