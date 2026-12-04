// 음성 전용 첫 화면. 글 없이 가운데 넓은 영역이 하나의 버튼이고, 위아래에 큰 아이콘 버튼이 있다.
// 톡: 카메라로 택 인식 / 꾹: 누르는 동안 말하기 / 좌우로 밀기: 지난 대화 듣기
// 마이크 버튼은 꾹 누르기와 '한 번 눌러 시작, 다시 눌러 끝' 둘 다 된다
// 아래로 밀기: 멈추기 / 위로 밀기: 설정
import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';
import * as ImagePicker from 'expo-image-picker';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, View, useWindowDimensions, type GestureResponderEvent } from 'react-native';

import { Orb, type OrbState } from '@/components/Orb';
import { VoiceButton } from '@/components/VoiceButton';
import { evaluateTag, extractTag, sendChat } from '@/lib/api';
import { guardReply } from '@/lib/guard';
import { startRecording, type Recording } from '@/lib/recorder';
import { onSpeaking, say, sayNext, stopSpeech } from '@/lib/speech';
import { useStore } from '@/lib/store';
import { addLog, loadLog } from '@/lib/voiceLog';
import { captureFromWebcam, canUseWebcam } from '@/lib/webcam';

const HOLD_MS = 450;
const SWIPE = 60;
const TAP_MS = 600;
const MAX_TALK_MS = 30_000;
const GUIDE = '화면을 톡 누르면 카메라, 꾹 누르고 말하면 질문입니다. 아래 초록 마이크는 한 번 눌러 말하고 다시 눌러 끝낼 수도 있습니다. 위쪽 네모 버튼은 멈춤과 취소입니다';
let guided = false;

/** 오래 걸리면 아직 하고 있다고 알려 준다. 화면을 못 보면 멈춘 것과 구분할 수 없다 */
const keepInformed = () => {
  const t = setInterval(() => say(['아직 확인하고 있습니다. 조금만 기다려 주세요']), 12_000);
  return () => clearInterval(t);
};
const buzz = () => { Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy).catch(() => {}); };
const message = (e: unknown) => {
  if (!(e instanceof Error)) return '알 수 없는 오류입니다';
  if (e.name === 'AbortError') return '응답이 너무 늦습니다';
  // 서버가 꺼져 있으면 브라우저가 영어 오류만 준다
  return /failed to fetch|network request failed/i.test(e.message) ? '서버에 연결하지 못했습니다' : e.message;
};
const when = (at: number) => new Date(at).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: 'numeric' });

export default function VoiceHome() {
  const { prefs, history, addHistory, current, setCurrent, chatSessionId } = useStore();
  const { width } = useWindowDimensions();
  const [mode, setMode] = useState<'idle' | 'listening' | 'thinking'>('idle');
  const [speaking, setSpeaking] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [started, setStarted] = useState(guided);
  const job = useRef(0);
  const aborter = useRef<AbortController | null>(null);
  const toggling = useRef(false);
  const micSeen = useRef(false);
  const talkLimit = useRef<ReturnType<typeof setTimeout> | null>(null);
  const shooting = useRef(false);
  const talkedAt = useRef(0);
  const busy = useRef(false);
  const touch = useRef({ x: 0, y: 0, held: false, down: false, swiped: false });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const recording = useRef<Promise<Recording> | null>(null);
  const cursor = useRef(-1);
  const playback = useRef<HTMLAudioElement | null>(null);

  const waiting = useRef<(() => void) | null>(null);

  function stopAll() {
    // 안내가 끝나길 기다리던 재생 예약부터 취소해야 멈춘 뒤에 녹음이 나오지 않는다
    waiting.current?.();
    waiting.current = null;
    stopSpeech();
    playback.current?.pause();
    playback.current = null;
    setPlaying(false);
  }

  useEffect(() => onSpeaking(setSpeaking), []);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
    if (talkLimit.current) clearTimeout(talkLimit.current);
  }, []);

  /** 새 작업을 시작한다. stale()이 참이면 그사이 취소된 것이라 결과를 버린다 */
  function begin() {
    const id = ++job.current;
    const controller = new AbortController();
    aborter.current = controller;
    busy.current = true;
    setMode('thinking');
    return { signal: controller.signal, stale: () => id !== job.current };
  }

  function finish() {
    busy.current = false;
    setMode('idle');
  }

  /** 멈춤 버튼: 말, 녹음, 기다리는 요청을 모두 그만둔다 */
  function cancel() {
    stopAll();
    const pending = recording.current;
    recording.current = null;
    if (talkLimit.current) clearTimeout(talkLimit.current);
    pending?.then((r) => r.stop()).catch(() => {});
    if (!pending && !busy.current) return;
    job.current += 1;
    aborter.current?.abort();
    finish();
    say(['취소했습니다']);
  }

  const remember = (kind: 'talk' | 'scan', audio: Blob | null, reply: string[]) => {
    cursor.current = -1;
    addLog({ id: Date.now(), kind, audio, reply }).catch(() => say(['이 대화는 저장하지 못했습니다']));
  };

  async function scan(source: 'camera' | 'library' = 'camera') {
    if (busy.current) return say(['아직 확인하고 있습니다']);
    if (shooting.current) return;
    stopAll();
    shooting.current = true;
    let asset: { uri: string; mimeType?: string | null; file?: Blob | null } | null = null;
    try {
      asset = await pickPhoto(source);
    } catch (e) {
      say([e instanceof Error && e.name === 'NotAllowedError' ? '카메라 권한을 허용해 주세요' : '카메라를 열지 못했습니다. 사진 불러오기 버튼을 써 주세요']);
    } finally {
      shooting.current = false;
    }
    if (asset) await readTag(asset);
  }

  async function pickPhoto(source: 'camera' | 'library') {
    if (source === 'camera' && canUseWebcam()) {
      const blob = await captureFromWebcam(() => say(['카메라가 켜졌습니다. 택을 가까이 대 주세요. 6초 뒤에 찍습니다']));
      if (!blob) { say(['촬영을 취소했습니다']); return null; }
      return { uri: '', mimeType: 'image/jpeg', file: blob };
    }
    // 웹은 누른 순간에 바로 열어야 브라우저가 허용한다
    if (source === 'camera' && Platform.OS !== 'web') {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) { say(['카메라 권한이 필요합니다. 휴대폰 설정에서 허용해 주세요']); return null; }
    }
    const result = source === 'camera'
      ? await ImagePicker.launchCameraAsync({ quality: 0.8 })
      : await ImagePicker.launchImageLibraryAsync({ quality: 0.8 });
    return result.canceled ? null : result.assets[0];
  }

  async function readTag(asset: { uri: string; mimeType?: string | null; file?: Blob | null }) {
    const task = begin();
    say(['택을 읽고 있습니다']);
    const quiet = keepInformed();
    try {
      const read = await extractTag(asset.uri, asset.mimeType, asset.file, task.signal);
      quiet();
      if (task.stale()) return;
      buzz();
      say(read.speech);
      // 못 읽은 사진은 직전에 본 옷 정보를 덮어쓰지 않는다
      if (read.tag.readability === 'poor') return remember('scan', null, read.speech);
      setCurrent({ tag: read.tag, evaluation: null });
      try {
        const evaluation = await evaluateTag(read.tag, prefs, task.signal);
        if (task.stale()) return;
        setCurrent({ tag: read.tag, evaluation });
        sayNext(evaluation.speech);
        const t = read.tag;
        addHistory({
          id: String(Date.now()), at: Date.now(),
          title: [t.brand, t.product_name].filter(Boolean).join(' ') || evaluation.quality.garment_type || '옷',
          price_krw: t.price?.amount_krw ?? null, total: evaluation.score.total,
          within_budget: evaluation.score.within_budget, lowest: evaluation.price.lowest,
          speech: [...read.speech, ...evaluation.speech],
        });
        remember('scan', null, [...read.speech, ...evaluation.speech]);
      } catch (e) {
        if (task.stale()) return;
        sayNext(['추천 점수는 계산하지 못했습니다', message(e)]);
        remember('scan', null, read.speech);
      }
    } catch (e) {
      if (!task.stale()) say(['택을 읽지 못했습니다', message(e)]);
    } finally {
      quiet();
      if (!task.stale()) finish();
    }
  }

  function listen() {
    if (busy.current) return say(['아직 확인하고 있습니다']);
    stopAll();
    buzz();
    setMode('listening');
    talkedAt.current = Date.now();
    talkLimit.current = setTimeout(() => answer(), MAX_TALK_MS);
    recording.current = startRecording();
    recording.current.catch((e) => {
      recording.current = null;
      setMode('idle');
      say([e instanceof Error && e.name === 'NotAllowedError' ? '마이크 권한을 허용해 주세요' : message(e)]);
    });
  }

  async function answer() {
    const pending = recording.current;
    recording.current = null;
    if (talkLimit.current) clearTimeout(talkLimit.current);
    if (!pending) return;
    const task = begin();
    buzz();
    let quiet = () => {};
    try {
      const rec = await pending.catch(() => null);
      if (!rec || task.stale()) return;
      const { audio, text, error } = await rec.stop();
      if (task.stale()) return;
      if (!text) {
        if (error === 'network') return say(['음성 인식 서버에 연결하지 못했습니다. 인터넷을 확인해 주세요']);
        if (error === 'not-allowed' || error === 'service-not-allowed') return say(['브라우저에서 음성 인식을 허용해 주세요']);
        return say(['말씀을 알아듣지 못했습니다. 마이크를 누르고 다시 말해 주세요']);
      }
      say(['질문을 확인하고 있습니다. 그만두려면 위쪽 네모 버튼을 눌러 주세요']);
      quiet = keepInformed();
      try {
        const tag = current?.tag ?? null;
        const res = await sendChat({
          session_id: chatSessionId, message: text, prefs,
          current_tag: tag, current_evaluation: current?.evaluation ?? null, history,
        }, task.signal);
        quiet();
        if (task.stale()) return;
        const reply = guardReply(res.speech.length ? res.speech : [res.reply], tag, history);
        say(reply);
        remember('talk', audio, reply);
      } catch (e) {
        quiet();
        if (task.stale()) return;
        say(['답변을 가져오지 못했습니다', message(e)]);
        remember('talk', audio, ['답변을 가져오지 못했습니다']);
      }
    } finally {
      quiet();
      if (!task.stale()) finish();
    }
  }

  /** 마이크 버튼: 짧게 누르면 계속 듣고 다시 누르면 끝, 길게 누르면 뗄 때 끝 */
  function micIn() {
    micSeen.current = true;
    toggling.current = recording.current !== null;
    if (toggling.current) answer();
    else listen();
  }

  /** 아주 순간적인 터치는 누름 시작 신호 없이 클릭만 온다 */
  function micClick() {
    if (!micSeen.current) {
      micIn();
      talkedAt.current = Date.now();
    }
    micSeen.current = false;
  }

  function micOut() {
    if (!micSeen.current || toggling.current) return;
    if (Date.now() - talkedAt.current >= TAP_MS) answer();
    else buzz(); // 여기서 말로 안내하면 녹음에 섞인다
  }

  function start() {
    guided = true;
    setStarted(true);
    say([GUIDE]);
  }

  /** step 1: 더 오래된 대화, -1: 더 최근 대화 */
  async function replay(step: 1 | -1) {
    if (busy.current) return;
    stopAll();
    const log = await loadLog().catch(() => []);
    if (!log.length) return say(['아직 저장된 대화가 없습니다']);
    cursor.current = Math.max(0, Math.min(log.length - 1, cursor.current + step));
    const e = log[cursor.current];
    const intro = `${log.length}개 중 ${cursor.current + 1}번째. ${when(e.id)}, ${e.kind === 'talk' ? '질문' : '택 인식'}`;
    if (!e.audio) return say([intro, ...e.reply]);
    say([intro]);
    const off = onSpeaking((on) => {
      if (on) return;
      off();
      waiting.current = null;
      const url = URL.createObjectURL(e.audio!);
      const a = new Audio(url);
      playback.current = a;
      setPlaying(true);
      a.onended = () => { URL.revokeObjectURL(url); if (playback.current !== a) return; setPlaying(false); say(['답변', ...e.reply]); };
      a.play().catch(() => { if (playback.current !== a) return; setPlaying(false); say(['녹음을 재생하지 못했습니다', ...e.reply]); });
    }, false);
    waiting.current = off;
  }

  /** 가장 최근 답을 다시 들려준다 */
  async function repeat() {
    if (busy.current) return;
    stopAll();
    const [last] = await loadLog().catch(() => []);
    say(last ? last.reply : ['아직 다시 들을 답이 없습니다']);
  }

  function openSettings() {
    stopAll();
    say(['설정 화면입니다']);
    router.push('/settings');
  }

  function down(ev: GestureResponderEvent) {
    const { pageX: x, pageY: y } = ev.nativeEvent;
    touch.current = { x, y, held: false, down: true, swiped: false };
    timer.current = setTimeout(() => {
      if (recording.current) return;
      touch.current.held = true;
      listen();
    }, HOLD_MS);
  }

  function move(ev: GestureResponderEvent) {
    const t = touch.current;
    if (t.held) return;
    if (Math.abs(ev.nativeEvent.pageX - t.x) > 15 || Math.abs(ev.nativeEvent.pageY - t.y) > 15) {
      t.swiped = true;
      if (timer.current) clearTimeout(timer.current);
    }
  }

  function up(ev: GestureResponderEvent) {
    const t = touch.current;
    if (!t.down) return;
    t.down = false;
    if (timer.current) clearTimeout(timer.current);
    if (t.held) return void answer();
    const dx = ev.nativeEvent.pageX - t.x;
    const dy = ev.nativeEvent.pageY - t.y;
    if (t.swiped) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE) return;
      if (Math.abs(dx) > Math.abs(dy)) return void replay(dx < 0 ? 1 : -1);
      if (dy > 0) return stopAll();
      return openSettings();
    }
    // 마이크 버튼으로 시작한 녹음 중에 화면을 누르면 녹음을 끝낸다
    if (recording.current) return void answer();
    scan();
  }

  const orb: OrbState = mode !== 'idle' ? mode : speaking || playing ? 'speaking' : 'idle';

  const status = STATUS[orb];
  const side = width < 360 ? 56 : 64;
  const stoppable = mode !== 'idle' || speaking || playing;

  return (
    <View style={styles.screen}>
      <View style={styles.top}>
        <View style={styles.pair}>
          <VoiceButton icon="play-skip-back" label="이전 대화 듣기" size={side} onPress={() => replay(1)} />
          <VoiceButton icon="play-skip-forward" label="다음 대화 듣기" size={side} onPress={() => replay(-1)} />
        </View>
        <View style={styles.pair}>
          <VoiceButton icon="stop" label="멈춤과 취소" size={side} fill={stoppable ? '#C40012' : '#1C1C1E'} onPress={cancel} />
          <VoiceButton icon="settings-outline" label="설정" size={side} onPress={openSettings} />
        </View>
      </View>

      <View
        style={styles.stage}
        accessible
        accessibilityRole="button"
        accessibilityLabel="AI 쇼핑 파트너"
        accessibilityHint={GUIDE}
        {...((Platform.OS === 'web' ? { tabIndex: 0, onKeyDown: (e: { key: string }) => { if (e.key === 'Enter' || e.key === ' ') scan(); } } : {}) as object)}
        accessibilityActions={[{ name: 'activate', label: '카메라로 택 인식' }, { name: 'previous', label: '지난 대화 듣기' }]}
        onAccessibilityAction={(e) => (e.nativeEvent.actionName === 'previous' ? replay(1) : scan())}
        onStartShouldSetResponder={() => true}
        onResponderTerminationRequest={() => false}
        onResponderGrant={down}
        onResponderMove={move}
        onResponderRelease={up}
        onResponderTerminate={() => { if (timer.current) clearTimeout(timer.current); if (touch.current.held) answer(); }}
      >
        <View pointerEvents="none" style={styles.center}>
          <Orb state={orb} size={Math.min(width, 393)} />
          {/* 지금 상태를 큰 그림 하나로 보여 준다 */}
          <Ionicons name={status.icon} size={44} color={status.color} />
        </View>
      </View>

      <View style={styles.bottom}>
        <VoiceButton icon="images-outline" label="사진 불러와서 택 인식" size={side} onPress={() => scan('library')} />
        <VoiceButton icon="camera" label="카메라로 택 인식" size={side + 12} color="#000000" fill="#FFFFFF" onPress={() => scan()} />
        <VoiceButton icon="mic" label={mode === 'listening' ? '말 끝내기' : '말하기. 꾹 누르거나, 한 번 눌러 시작하고 다시 눌러 끝'} size={side + 28} color="#000000" fill={mode === 'listening' ? '#FFFFFF' : '#16D873'} onPressIn={micIn} onPressOut={micOut} onPress={micClick} />
        <VoiceButton icon="refresh" label="마지막 답 다시 듣기" size={side} onPress={repeat} />
      </View>

      {/* 브라우저는 한 번 누르기 전에는 소리를 낼 수 없어, 처음에는 화면 전체를 시작 버튼으로 둔다 */}
      {!started && (
        <Pressable accessibilityRole="button" accessibilityLabel="화면을 눌러 시작하면 사용법을 들려 드립니다" onPress={start} style={styles.start}>
          <Ionicons name="volume-high" size={120} color="#16D873" />
          <Ionicons name="finger-print" size={72} color="#FFFFFF" />
        </Pressable>
      )}
    </View>
  );
}

const STATUS = {
  idle: { icon: 'mic-outline', color: '#8E8E93' },
  listening: { icon: 'mic', color: '#16D873' },
  thinking: { icon: 'hourglass-outline', color: '#FFD400' },
  speaking: { icon: 'volume-high', color: '#FFFFFF' },
} as const;

const noSelect = (Platform.OS === 'web' ? { userSelect: 'none', touchAction: 'none', cursor: 'pointer' } : null) as object | null;

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#000000' },
  top: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: 12, paddingTop: 12 },
  pair: { flexDirection: 'row', gap: 8 },
  start: { ...StyleSheet.absoluteFill, backgroundColor: '#000000', alignItems: 'center', justifyContent: 'center', gap: 40 },
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center', ...noSelect },
  center: { alignItems: 'center', gap: 8 },
  bottom: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 12, paddingBottom: 36 },
});
