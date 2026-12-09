import Ionicons from '@expo/vector-icons/Ionicons';
import { useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Platform, StyleSheet, Text, TextInput, View } from 'react-native';

import { BigButton } from '@/components/BigButton';
import { Card } from '@/components/Card';
import { IconButton } from '@/components/IconButton';
import { Screen } from '@/components/Screen';
import { Touchable } from '@/components/Touchable';
import { clearChatSession, sendChat } from '@/lib/api';
import { useExploreTarget } from '@/lib/explore';
import { guardReply } from '@/lib/guard';
import { playCue, say, stopSpeech } from '@/lib/speech';
import { useStore } from '@/lib/store';
import { font, radius, useTheme } from '@/lib/theme';
import { addLog } from '@/lib/voiceLog';

const QUICK_QUESTIONS = [
  '예산 안에 제일 좋은 옷은?',
  '본 옷들 비교해 줘',
  '이 옷 세탁 어떻게 해?',
  '소재 장단점 알려 줘',
];

type WebSpeechRec = {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};

function createWebSpeechRecognition(): WebSpeechRec | null {
  if (Platform.OS !== 'web' || typeof window === 'undefined') return null;
  const w = window as unknown as {
    SpeechRecognition?: new () => WebSpeechRec;
    webkitSpeechRecognition?: new () => WebSpeechRec;
  };
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.lang = 'ko-KR';
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  return rec;
}

export default function ChatScreen() {
  const c = useTheme();
  const {
    prefs, profile, setProfile, styleSignals, addStyleSignal,
    pendingProfileUpdate, setPendingProfileUpdate,
    history, current, chatSessionId, chatMessages, addChatMessage, clearChatMessages,
  } = useStore();
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<ComponentRef<typeof TextInput>>(null);
  const recRef = useRef<WebSpeechRec | null>(null);

  const { ref: inputBoxRef, focused: inputFocused } = useExploreTarget({
    label: `질문 입력칸, ${draft ? `입력된 내용 ${draft}` : '비어 있음'}`,
    hint: '두 번 탭하면 질문을 입력할 수 있습니다.',
    onActivate: () => inputRef.current?.focus(),
  });

  async function ask(raw: string) {
    const text = raw.trim();
    if (!text || busy) return;
    setDraft('');
    setError(null);
    setBusy(true);
    addChatMessage({ id: `u-${Date.now()}`, role: 'user', text });
    say(['확인하고 있습니다']);

    try {
      const res = await sendChat({
        session_id: chatSessionId,
        message: text,
        prefs,
        current_tag: current?.tag ?? null,
        current_evaluation: current?.evaluation ?? null,
        history,
        user_profile: profile,
        style_signals: styleSignals,
        pending_profile_update: pendingProfileUpdate,
      });
      if (res.profile_update?.action === 'saved' && res.profile_update.profile) {
        setProfile(res.profile_update.profile);
        setPendingProfileUpdate(null);
      } else if (res.profile_update?.action === 'propose' && res.profile_update.profile) {
        setPendingProfileUpdate(res.profile_update.profile);
      } else if (res.profile_update?.action === 'dismissed') {
        setPendingProfileUpdate(null);
      }
      if (res.detected_style) {
        addStyleSignal({ query: text, style: res.detected_style, at: Date.now() });
      }
      const guarded = guardReply(
        res.speech.length ? res.speech : [res.reply],
        current?.tag ?? null,
        history,
        res.tools_used,
      );
      const replyText = guarded.join(' ');
      addChatMessage({
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: replyText,
        speech: guarded,
        tools_used: res.tools_used,
      });
      say(guarded);
      addLog({ id: Date.now(), kind: 'talk', audio: null, reply: guarded }).catch(() => {});
    } catch (e) {
      const msg = e instanceof Error && e.name !== 'AbortError' ? e.message : '응답이 너무 늦습니다.';
      setError(msg);
      say(['답변을 가져오지 못했습니다', msg]);
    } finally {
      setBusy(false);
    }
  }

  function toggleVoice() {
    if (listening) {
      playCue('end');
      recRef.current?.stop();
      setListening(false);
      return;
    }
    const rec = createWebSpeechRecognition();
    if (!rec) {
      say(['키보드의 마이크 버튼으로 말씀하거나 아래 입력칸에 글로 물어보세요']);
      inputRef.current?.focus();
      return;
    }
    stopSpeech();
    playCue('start');
    recRef.current = rec;
    setListening(true);
    rec.onresult = (e) => {
      const transcript = e.results?.[0]?.[0]?.transcript?.trim();
      setListening(false);
      if (transcript) {
        playCue('end');
        ask(transcript);
      }
    };
    rec.onerror = () => {
      setListening(false);
      say(['음성을 알아듣지 못했습니다. 다시 말씀해 주세요']);
    };
    rec.onend = () => setListening(false);
    rec.start();
  }

  function resetChat() {
    clearChatSession(chatSessionId).catch(() => {});
    clearChatMessages();
    setError(null);
    say(['대화 내역을 지웠습니다']);
  }

  const contextSummary = current?.tag
    ? `지금 보는 옷: ${[current.tag.brand, current.tag.product_name].filter(Boolean).join(' ') || '방금 찍은 옷'} · 본 옷 ${history.length}벌`
    : `본 옷 ${history.length}벌을 기억하고 있어요`;

  return (
    <Screen
      subtitle="AI 쇼핑 도우미"
      title="무엇이 궁금하세요?"
      right={
        chatMessages.length > 0 ? (
          <IconButton icon="trash-outline" label="대화 지우기" hint="대화 기억을 처음부터 비웁니다." onPress={resetChat} />
        ) : undefined
      }
    >
      <View style={[styles.contextBar, { backgroundColor: c.surface, borderColor: c.border }]} accessible>
        <View style={[styles.contextIcon, { backgroundColor: c.tint.indigo }]}>
          <Ionicons name="sparkles" size={20} color={c.onTint} />
        </View>
        <Text style={[styles.contextText, { color: c.text }]}>{contextSummary}</Text>
      </View>

      <BigButton
        label={listening ? '듣는 중… (탭하면 중지)' : '마이크로 질문하기'}
        icon={listening ? 'stop-circle' : 'mic'}
        variant="primary"
        hint="음성으로 질문합니다. 말이 끝나면 자동으로 물어봅니다."
        onPress={toggleVoice}
        disabled={busy}
      />

      <Card>
        <Text style={[styles.sectionLabel, { color: c.sub }]}>자주 묻는 질문</Text>
        <View style={styles.chips}>
          {QUICK_QUESTIONS.map((q) => (
            <Touchable
              key={q}
              label={q}
              hint="두 번 탭하면 바로 물어봅니다."
              onPress={() => ask(q)}
              disabled={busy}
              style={[styles.chip, { backgroundColor: c.surfaceAlt, borderColor: c.border }]}
            >
              <Text style={[styles.chipText, { color: c.text }]}>{q}</Text>
              <Ionicons name="arrow-up-circle" size={26} color={c.primary} />
            </Touchable>
          ))}
        </View>
      </Card>

      <Card>
        <Text style={[styles.sectionLabel, { color: c.sub }]}>글로 물어보기</Text>
        <View ref={inputBoxRef} collapsable={false}>
          <TextInput
            ref={inputRef}
            value={draft}
            onChangeText={setDraft}
            placeholder="예: 예산 20만원으로 바꾸면 어때?"
            placeholderTextColor={c.sub}
            accessibilityLabel="질문 입력칸"
            returnKeyType="send"
            onSubmitEditing={() => ask(draft)}
            style={[styles.input, { color: c.text, backgroundColor: c.surfaceAlt, borderColor: inputFocused ? c.focus : c.border }]}
          />
        </View>
        <BigButton
          label="질문 보내기"
          icon="send"
          variant="secondary"
          hint="입력한 질문을 AI 도우미에게 보냅니다."
          onPress={() => ask(draft)}
          disabled={busy || !draft.trim()}
        />
      </Card>

      {busy && (
        <Card style={styles.status}>
          <ActivityIndicator size="large" color={c.primary} />
          <Text style={[styles.body, { color: c.text }]} accessibilityLiveRegion="polite">
            도구로 확인하고 답을 정리하는 중…
          </Text>
        </Card>
      )}

      {error && (
        <Card>
          <Text style={[styles.body, { color: c.danger }]} accessibilityLiveRegion="assertive">
            {error}
          </Text>
        </Card>
      )}

      {chatMessages.map((m) => (
        <Card
          key={m.id}
          style={m.role === 'user' ? { backgroundColor: c.primary, borderColor: c.primary, marginLeft: 40 } : { marginRight: 24 }}
        >
          <Text style={[styles.roleLabel, { color: m.role === 'user' ? c.onPrimary : c.sub }]}>
            {m.role === 'user' ? '내 질문' : 'AI 쇼핑 파트너 답변'}
          </Text>
          <Text style={[styles.msgText, { color: m.role === 'user' ? c.onPrimary : c.text }]}>{m.text}</Text>
          {m.tools_used && m.tools_used.length > 0 && (
            <View style={styles.toolRow}>
              {m.tools_used.map((t, i) => (
                <View key={`${t.tool}-${i}`} style={[styles.toolChip, { backgroundColor: c.surfaceAlt, borderColor: c.border }]}>
                  <Text style={[styles.toolText, { color: c.sub }]}>
                    {t.label}: {t.summary}
                  </Text>
                </View>
              ))}
            </View>
          )}
          {m.role === 'assistant' && (
            <Touchable
              label="이 답변 다시 듣기"
              hint="방금 받은 답변을 소리 내어 다시 읽어 줍니다."
              onPress={() => say(m.speech?.length ? m.speech : [m.text])}
              style={[styles.replayBtn, { backgroundColor: c.surfaceAlt, borderColor: c.surfaceAlt }]}
            >
              <Ionicons name="volume-high" size={22} color={c.primary} />
              <Text style={[styles.replayText, { color: c.text }]}>다시 듣기</Text>
            </Touchable>
          )}
        </Card>
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  contextBar: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 14, borderRadius: radius.tile, borderWidth: 1.5 },
  contextIcon: { width: 36, height: 36, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  contextText: { flex: 1, fontSize: font.small, fontWeight: '600', lineHeight: 26 },
  sectionLabel: { fontSize: font.small - 2, fontWeight: '600' },
  chips: { gap: 8 },
  chip: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingVertical: 14, paddingHorizontal: 16, borderRadius: radius.tile, borderWidth: 1, minHeight: 58 },
  chipText: { flex: 1, fontSize: font.small, fontWeight: '600' },
  input: {
    borderWidth: 2,
    borderRadius: radius.tile,
    paddingHorizontal: 16,
    paddingVertical: 14,
    fontSize: font.body,
    minHeight: 64,
  },
  status: { alignItems: 'center', paddingVertical: 24 },
  body: { fontSize: font.body, lineHeight: 32, textAlign: 'center' },
  roleLabel: { fontSize: 16, fontWeight: '600' },
  msgText: { fontSize: font.body, lineHeight: 34, fontWeight: '500' },
  toolRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  toolChip: { paddingHorizontal: 10, paddingVertical: 6, borderRadius: 10, borderWidth: 1 },
  toolText: { fontSize: 15, fontWeight: '700' },
  replayBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    paddingVertical: 12,
    borderRadius: radius.tile,
    borderWidth: 1,
    minHeight: 52,
  },
  replayText: { fontSize: font.small, fontWeight: '600' },
});
