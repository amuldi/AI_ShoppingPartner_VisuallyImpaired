// 음성 전용 첫 화면. 글자·자막·하단 탭 없이 가운데 입자 구와 큰 아이콘 버튼만 둔다.
// 처음 시작하면 음성으로 신체 정보와 선호 스타일을 묻고 영구 저장한다.
// 유행하는 옷, 특정 매장(무신사 등) 추천·성분 안내, 스타일 변화 감지 후 업데이트 확인까지 모두 음성으로 대화한다.
import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';
import * as ImagePicker from 'expo-image-picker';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, View, useWindowDimensions, type GestureResponderEvent } from 'react-native';

import { Orb, type OrbState } from '@/components/Orb';
import { VoiceButton } from '@/components/VoiceButton';
import { analyzeGarment, evaluateTag, extractTag, logClient, sendChat } from '@/lib/api';
import { guardReply } from '@/lib/guard';
import { mergeTags, missingTagPart } from '@/lib/mergeTag';
import { startRecording, type Recording } from '@/lib/recorder';
import { onSpeaking, playCue, say, sayNext, stopSpeech } from '@/lib/speech';
import { useStore } from '@/lib/store';
import { useTheme } from '@/lib/theme';
import { addLog, loadLog } from '@/lib/voiceLog';
import { captureFromWebcam, canUseWebcam, type CaptureMode } from '@/lib/webcam';

const HOLD_MS = 450;
const SWIPE = 60;
const TAP_MS = 650;
const MAX_TALK_MS = 30_000;
const MIN_TALK_MS = 1500; // 시작 직후(1.5초 안)의 종료 터치는 실수로 보고 무시한다
const COARSE = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches;

const MERGE_WINDOW_MS = 180_000; // 3분 안에 가격택과 소재 라벨을 이어 찍으면 자동으로 합친다

// 음성으로 택 촬영, 온라인 가격비교(가격택 촬영 유도), 옷 촬영·질문을 요청했는지 판별
const TAG_SCAN_CMD = /(택|라벨|태그).{0,10}(찍어|촬영|읽어|봐\s*줘|인식)/;
const PRICE_COMPARE_Q =
  /(온라인|인터넷|최저가|가격\s*비교).{0,18}(얼마|싸|비싸|비교|알려|찾아|사면)|(얼마|싸|비싸|비교|얼만지).{0,14}(온라인|인터넷|최저가)/;
const NON_VISUAL_Q = /(세탁|빨래|건조기|다림질|표백|예산|최저가|비교|점수|유행|잘\s*팔리|추천|무신사|유니클로|자라|노스페이스|업데이트)/;
const GARMENT_VISUAL_Q =
  /(옷|이거|이\s*옷|자켓|재킷|코트|바지|셔츠|니트|티셔츠|패딩|후드|츄리닝).{0,14}(찍어|촬영|봐\s*줘|보여\s*줄|어떤\s*옷|무슨\s*옷|무슨\s*색|어울려|어울릴|어울리나|어때)|^(이\s*옷|이거).{0,8}(어때|뭐야|어떤|무슨)|사진\s*찍어|카메라로?\s*(봐|찍)/;
const YES_CAMERA = /^(응|어|네|예|그래|좋아|알았어|오케이|ok|찍어|찍을게|촬영|켜|켜줘|카메라)/i;
const NO_CAMERA = /(아니|없어|안\s*찍|택\s*없|그냥|취소|괜찮|싫|몰라|패스|말고|없이)/;

type PendingCamera =
  | { kind: 'price_tag'; question: string; audio: Blob | null }
  | { kind: 'garment'; question: string; audio: Blob | null }
  | { kind: 'tag' };

const ONBOARD_GUIDE =
  '안녕하세요, AI 쇼핑 파트너입니다. 처음 오셨네요. 먼저 키와 체형 같은 신체 정보와, 츄리닝이나 부드럽고 편한 옷처럼 평소 좋아하시는 옷 스타일을 아래 초록 마이크 버튼을 눌러 말씀해 주세요. 한 번 말씀하시면 계속 기억해 드립니다.';
const RETURN_GUIDE =
  '안녕하세요, AI 쇼핑 파트너입니다. 저장해 두신 체형과 취향으로 도와드릴게요. 아래 초록 마이크를 눌러 유행하는 옷이나 매장 추천을 물어보시거나, 카메라 버튼으로 택을 찍어 주세요.';

let guided = false;

/** 오래 걸리면 아직 하고 있다고 알려 준다. 화면을 못 보면 멈춘 것과 구분할 수 없다 */
const keepInformed = () => {
  const t = setInterval(() => say(['아직 확인하고 있습니다. 조금만 기다려 주세요']), 14_000);
  return () => clearInterval(t);
};
const buzz = () => {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy).catch(() => {});
};
const message = (e: unknown) => {
  if (!(e instanceof Error)) return '알 수 없는 오류입니다';
  if (e.name === 'AbortError') return '응답이 너무 늦습니다';
  return /failed to fetch|network request failed/i.test(e.message) ? '서버에 연결하지 못했습니다' : e.message;
};
const when = (at: number) =>
  new Date(at).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: 'numeric' });

export default function VoiceHome() {
  const c = useTheme();
  const {
    prefs,
    profile,
    profileHydrated,
    setProfile,
    styleSignals,
    addStyleSignal,
    pendingProfileUpdate,
    setPendingProfileUpdate,
    history,
    addHistory,
    current,
    setCurrent,
    chatSessionId,
    addChatMessage,
  } = useStore();
  const { width } = useWindowDimensions();

  const [mode, setMode] = useState<'idle' | 'listening' | 'thinking'>('idle');
  const [speaking, setSpeaking] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [started, setStarted] = useState(guided);

  const job = useRef(0);
  const aborter = useRef<AbortController | null>(null);
  const talkLimit = useRef<ReturnType<typeof setTimeout> | null>(null);
  const shooting = useRef(false);
  const talkedAt = useRef(0);
  const micDownState = useRef<'none' | 'started' | 'stopped'>('none');
  const lastScanAt = useRef(0);
  const busy = useRef(false);
  const touch = useRef({ x: 0, y: 0, held: false, down: false, swiped: false });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const recording = useRef<Promise<Recording> | null>(null);
  const cursor = useRef(-1);
  const playback = useRef<HTMLAudioElement | null>(null);
  const waiting = useRef<(() => void) | null>(null);
  const pendingCamera = useRef<PendingCamera | null>(null);

  function stopAll() {
    waiting.current?.();
    waiting.current = null;
    stopSpeech();
    playback.current?.pause();
    playback.current = null;
    setPlaying(false);
  }

  useEffect(() => onSpeaking(setSpeaking), []);
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
      if (talkLimit.current) clearTimeout(talkLimit.current);
    },
    [],
  );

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
    pendingCamera.current = null;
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
    addLog({ id: Date.now(), kind, audio, reply }).catch(() => {});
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
      say([
        e instanceof Error && e.name === 'NotAllowedError'
          ? '카메라 권한을 허용해 주세요'
          : '카메라를 열지 못했습니다. 사진 불러오기 버튼을 써 주세요',
      ]);
    } finally {
      shooting.current = false;
    }
    if (asset) await readTag(asset);
  }

  async function pickPhoto(
    source: 'camera' | 'library',
    captureMode: CaptureMode = 'tag',
    customPrompt?: string,
  ) {
    if (source === 'camera' && canUseWebcam()) {
      const blob = await captureFromWebcam(
        () =>
          say([
            customPrompt ??
              (captureMode === 'tag'
                ? '카메라가 켜졌습니다. 택을 가까이 대고 잠시 멈춰 주세요. 택이 보이면 자동으로 찍습니다'
                : '카메라가 켜졌습니다. 옷을 보여 주시고 찍어라고 말씀하시거나, 잠시 멈춰 계시면 자동으로 찍습니다'),
          ]),
        {
          mode: captureMode,
          onHint: () =>
            say(['택을 화면 가운데에 조금 더 가까이 대고 멈춰 주세요. 바로 찍으시려면 찍어라고 말씀하세요']),
        },
      );
      if (!blob) {
        if (!customPrompt) say(['촬영을 취소했습니다']);
        return null;
      }
      return { uri: '', mimeType: 'image/jpeg', file: blob };
    }
    if (source === 'camera' && Platform.OS !== 'web') {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        say(['카메라 권한이 필요합니다. 휴대폰 설정에서 허용해 주세요']);
        return null;
      }
    }
    const result =
      source === 'camera'
        ? await ImagePicker.launchCameraAsync({ quality: 0.85 })
        : await ImagePicker.launchImageLibraryAsync({ quality: 0.85 });
    return result.canceled ? null : result.assets[0];
  }

  /** 음성으로 "매장에서 25만원인데 온라인에서 얼마야?"라고 물었을 때:
   *  1) 사용자가 가격택 촬영에 동의하면 카메라로 자동 촬영 후 온라인 최저가/시세와 비교
   *  2) 가격택이 없거나 촬영을 거절하면 같은 브랜드·종류 유사 상품의 온라인 가격과 추천 상품으로 바로 비교 안내 */
  async function compareOnlinePriceByVoice(question: string, audio: Blob | null, skipCamera = false) {
    if (shooting.current) return;
    stopAll();
    let asset: { uri: string; mimeType?: string | null; file?: Blob | null } | null = null;
    if (!skipCamera) {
      shooting.current = true;
      try {
        asset = await pickPhoto(
          'camera',
          'tag',
          '카메라를 켰습니다. 옷의 가격택을 가까이 대고 잠시 멈춰 주세요. 택이 보이면 자동으로 찍습니다',
        );
      } catch {
        asset = null;
      } finally {
        shooting.current = false;
      }
    }

    const task = begin();
    let scannedTag = current?.tag ?? null;
    let chatMsg = question;
    let quiet = () => {};

    try {
      if (asset) {
        say(['가격택을 찍었습니다. 택 정보와 온라인 가격을 비교하고 있어요']);
        quiet = keepInformed();
        try {
          const read = await extractTag(asset.uri, asset.mimeType, asset.file, task.signal);
          if (task.stale()) return;
          if (read.tag.readability !== 'poor') {
            scannedTag = read.tag;
            lastScanAt.current = Date.now();
            setCurrent({ tag: read.tag, evaluation: null });
          } else {
            chatMsg = `${question} (가격택이 흐려서 품번을 읽지 못했습니다. 말씀하신 브랜드와 종류의 유사 상품 온라인 시세와 추천 상품으로 비교해 주세요.)`;
          }
        } catch {
          chatMsg = `${question} (가격택 판독에 실패했습니다. 말씀하신 브랜드와 종류의 유사 상품 온라인 시세와 추천 상품으로 비교해 주세요.)`;
        }
      } else {
        say(['가격택이 없으시군요. 비슷한 상품의 온라인 가격과 추천 상품을 바로 찾아볼게요']);
        quiet = keepInformed();
        chatMsg = `${question} (가격택이 없어서 품번을 모릅니다. 같은 브랜드와 종류의 유사 상품 온라인 시세를 비교하고 비슷한 추천 상품도 함께 알려 주세요.)`;
      }

      if (task.stale()) return;
      const res = await sendChat(
        {
          session_id: chatSessionId,
          message: chatMsg,
          prefs,
          current_tag: scannedTag,
          current_evaluation: null,
          history,
          user_profile: profile,
          style_signals: styleSignals,
          pending_profile_update: pendingProfileUpdate,
        },
        task.signal,
      );
      quiet();
      if (task.stale()) return;
      buzz();
      playCue('done');
      const reply = guardReply(
        res.speech.length ? res.speech : [res.reply],
        scannedTag,
        history,
        res.tools_used,
      );
      addChatMessage({ id: `u-${Date.now()}`, role: 'user', text: question });
      addChatMessage({ id: `a-${Date.now()}`, role: 'assistant', text: reply.join(' '), speech: reply, tools_used: res.tools_used });
      say(reply);
      remember('talk', audio, reply);
    } catch (e) {
      quiet();
      if (!task.stale()) say(['온라인 가격을 비교하지 못했습니다', message(e)]);
    } finally {
      quiet();
      if (!task.stale()) finish();
    }
  }

  /** 음성으로 "이 옷 어떤 옷이야?"처럼 물었을 때 옷을 촬영해 바로 분석해 답한다 */
  async function inspectGarmentByVoice(question: string, audio: Blob | null) {
    if (shooting.current) return;
    stopAll();
    shooting.current = true;
    let asset: { uri: string; mimeType?: string | null; file?: Blob | null } | null = null;
    try {
      asset = await pickPhoto('camera', 'garment');
    } catch (e) {
      say([
        e instanceof Error && e.name === 'NotAllowedError'
          ? '카메라 권한을 허용해 주세요'
          : '카메라를 열지 못했습니다',
      ]);
    } finally {
      shooting.current = false;
    }
    if (!asset) return;

    const task = begin();
    say(['옷을 찍었습니다. 자세히 살펴보고 있어요']);
    const quiet = keepInformed();
    try {
      const res = await analyzeGarment(
        {
          uri: asset.uri,
          mimeType: asset.mimeType,
          file: asset.file,
          question,
          user_profile: profile,
          prefs,
        },
        task.signal,
      );
      quiet();
      if (task.stale()) return;
      buzz();
      playCue('done');
      const reply = res.speech.length ? res.speech : [res.reply];
      addChatMessage({ id: `u-${Date.now()}`, role: 'user', text: question });
      addChatMessage({ id: `a-${Date.now()}`, role: 'assistant', text: res.reply, speech: reply });
      say(reply);
      remember('talk', audio, reply);
    } catch (e) {
      quiet();
      if (!task.stale()) say(['옷을 살펴보지 못했습니다', message(e)]);
    } finally {
      quiet();
      if (!task.stale()) finish();
    }
  }

  async function readTag(asset: { uri: string; mimeType?: string | null; file?: Blob | null }) {
    const task = begin();
    say(['택을 찍었습니다. 내용을 읽고 있어요']);
    const quiet = keepInformed();
    try {
      const read = await extractTag(asset.uri, asset.mimeType, asset.file, task.signal);
      quiet();
      if (task.stale()) return;
      buzz();
      playCue('done');

      if (read.tag.readability === 'poor') {
        say(read.speech);
        return remember('scan', null, read.speech);
      }

      // 3분 안에 가격택과 소재 라벨을 번갈아 찍었으면 자동으로 합쳐서 완전한 점수를 낸다
      const prev = current?.tag ?? null;
      const prevMissing = missingTagPart(prev);
      const shouldAutoMerge =
        !!prev &&
        Date.now() - lastScanAt.current <= MERGE_WINDOW_MS &&
        ((prevMissing === 'material' && read.tag.composition.length > 0 && !read.tag.price?.amount_krw) ||
          (prevMissing === 'price' && !!read.tag.price?.amount_krw && read.tag.composition.length === 0));

      const finalTag = shouldAutoMerge && prev ? mergeTags(prev, read.tag) : read.tag;
      lastScanAt.current = Date.now();

      const readSpeech = shouldAutoMerge ? ['방금 본 택 정보와 합쳐서 계산할게요', ...read.speech] : read.speech;
      say(readSpeech);
      setCurrent({ tag: finalTag, evaluation: null });

      try {
        const evaluation = await evaluateTag(finalTag, prefs, task.signal);
        if (task.stale()) return;
        setCurrent({ tag: finalTag, evaluation });

        const missing = missingTagPart(finalTag);
        const hintLine =
          missing === 'material'
            ? '같은 옷의 소재 라벨을 이어 찍어 주시면 추천 점수도 알려 드릴게요'
            : missing === 'price'
              ? '같은 옷의 가격택을 이어 찍어 주시면 예산과 최저가 비교까지 알려 드릴게요'
              : null;

        const evalSpeech = hintLine ? [...evaluation.speech, hintLine] : evaluation.speech;
        sayNext(evalSpeech);

        const title =
          [finalTag.brand, finalTag.product_name].filter(Boolean).join(' ') ||
          evaluation.quality.garment_type ||
          '옷';
        addHistory({
          id: String(Date.now()),
          at: Date.now(),
          title,
          price_krw: finalTag.price?.amount_krw ?? null,
          total: evaluation.score.total,
          within_budget: evaluation.score.within_budget,
          lowest: evaluation.price.lowest,
          speech: [...readSpeech, ...evalSpeech],
        });
        remember('scan', null, [...readSpeech, ...evalSpeech]);
      } catch (e) {
        if (task.stale()) return;
        sayNext(['추천 점수는 계산하지 못했습니다', message(e)]);
        remember('scan', null, readSpeech);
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
    playCue('start');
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
    playCue('end');
    let quiet = () => {};
    try {
      const rec = await pending.catch(() => null);
      if (!rec || task.stale()) return;
      const { audio, text, error, diag } = await rec.stop();
      if (task.stale()) return;
      logClient(text ? 'voice-ok' : 'voice-empty', `${diag} error=${error}`);
      if (!text) {
        if (error === 'network') return say(['음성 인식 서버에 연결하지 못했습니다. 인터넷을 확인해 주세요']);
        if (error === 'not-allowed' || error === 'service-not-allowed') {
          return say(['브라우저에서 음성 인식을 허용해 주세요']);
        }
        if (error === 'silent') {
          return say(['소리가 들어오지 않았습니다. 마이크를 누르고, 휴대폰에 가까이 대고 말해 주세요']);
        }
        return say(['말씀을 알아듣지 못했습니다. 마이크를 누르고 다시 말해 주세요']);
      }

      // 0) 직전에 "카메라를 켤까요?"라고 물어본 상태라면 사용자의 동의/거절을 먼저 처리한다
      const askCam = pendingCamera.current;
      if (askCam) {
        if (YES_CAMERA.test(text) && !NO_CAMERA.test(text)) {
          pendingCamera.current = null;
          job.current += 1;
          finish();
          if (askCam.kind === 'tag') return void scan('camera');
          if (askCam.kind === 'price_tag') return void compareOnlinePriceByVoice(askCam.question, askCam.audio, false);
          return void inspectGarmentByVoice(askCam.question, askCam.audio);
        }
        if (NO_CAMERA.test(text)) {
          pendingCamera.current = null;
          job.current += 1;
          finish();
          if (askCam.kind === 'price_tag') {
            return void compareOnlinePriceByVoice(askCam.question, askCam.audio, true);
          }
          return say(['알겠어요. 촬영하지 않을게요. 필요하실 때 다시 말씀해 주세요']);
        }
        // 전혀 다른 새 질문을 했다면 이전 촬영 확인은 비우고 새 질문으로 진행
        pendingCamera.current = null;
      }

      // 1) 음성으로 "택 찍어줘 / 라벨 읽어줘" → 바로 켜지 않고 먼저 물어본다
      if (TAG_SCAN_CMD.test(text)) {
        pendingCamera.current = { kind: 'tag' };
        return say(['택을 읽으려면 카메라로 촬영해야 해요. 지금 카메라를 켤까요? 응이라고 말씀하시면 바로 켜 드릴게요']);
      }
      // 2) 음성으로 "온라인에서 사면 얼마야? / 최저가 비교" → 가격택 촬영 여부를 먼저 물어본다
      // 가격택 촬영을 권하는 건 '지금 눈앞의 옷'을 가리킬 때만이다. 금액을 말했거나(예: 25만 원인데),
      // 방금 추천한 옷·이미 찍은 택을 묻거나, 브랜드·상품을 직접 말하면 촬영 없이 바로 대화 에이전트가 답한다.
      const pointsAtHere = /(이\s*(옷|패딩|코트|자켓|재킷|셔츠|바지|니트)|이거|이건|지금\s*(보|입|들)|여기|들고|가격택|택\s*(보|읽))/.test(text);
      const refersEarlier = /(추천|아까|방금|그\s*(옷|패딩|코트|제품|상품)|그거|해\s*준|한\s*옷|말한|알려\s*준|위\s*(옷|상품))/.test(text);
      const statesPrice = /(\d+\s*만\s*원?|\d{1,3}(,\d{3})+\s*원)/.test(text);
      const namesItem = /(노스페이스|무신사|유니클로|에잇세컨즈|자라|컬럼비아|나이키|아디다스)/.test(text);
      const needsTag = pointsAtHere && !refersEarlier && !statesPrice && !namesItem && !current?.tag?.product_code;
      if (PRICE_COMPARE_Q.test(text) && needsTag) {
        pendingCamera.current = { kind: 'price_tag', question: text, audio };
        return say([
          '정확한 비교를 위해 옷의 가격택을 촬영할까요? 찍으시려면 응이라고 말씀해 주시고, 가격택이 없으시면 없어 또는 아니라고 말씀해 주세요. 비슷한 상품의 온라인 가격을 찾아 드릴게요',
        ]);
      }
      // 3) 음성으로 "이 옷 어떤 옷이야? / 나한테 어울려?" → 카메라를 켤지 먼저 물어본다
      if (GARMENT_VISUAL_Q.test(text) && !NON_VISUAL_Q.test(text)) {
        pendingCamera.current = { kind: 'garment', question: text, audio };
        return say(['옷을 자세히 보려면 카메라로 촬영해야 해요. 지금 카메라를 켜서 옷을 찍을까요? 응이라고 말씀하시면 카메라를 켤게요']);
      }

      addChatMessage({ id: `u-${Date.now()}`, role: 'user', text });
      say(['확인하고 있습니다']);
      quiet = keepInformed();
      try {
        const tag = current?.tag ?? null;
        const res = await sendChat(
          {
            session_id: chatSessionId,
            message: text,
            prefs,
            current_tag: tag,
            current_evaluation: current?.evaluation ?? null,
            history,
            user_profile: profile,
            style_signals: styleSignals,
            pending_profile_update: pendingProfileUpdate,
          },
          task.signal,
        );
        quiet();
        if (task.stale()) return;

        // 영구 취향 프로필 저장 / 변경 제안 / 거절 반영
        if (res.profile_update?.action === 'saved' && res.profile_update.profile) {
          setProfile(res.profile_update.profile);
          setPendingProfileUpdate(null);
        } else if (res.profile_update?.action === 'propose' && res.profile_update.profile) {
          setPendingProfileUpdate(res.profile_update.profile);
        } else if (res.profile_update?.action === 'dismissed') {
          setPendingProfileUpdate(null);
        }

        // 사용자가 찾은 스타일 기록 누적 (장기 취향 변화 감지용)
        if (res.detected_style) {
          addStyleSignal({ query: text, style: res.detected_style, at: Date.now() });
        }

        const reply = guardReply(
          res.speech.length ? res.speech : [res.reply],
          tag,
          history,
          res.tools_used,
        );
        addChatMessage({
          id: `a-${Date.now()}`,
          role: 'assistant',
          text: reply.join(' '),
          speech: reply,
          tools_used: res.tools_used,
        });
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

  /** 마이크 버튼: 한 번 누르면 시작, 다시 누르면 끝. 길게(0.65초+) 누르고 있으면 뗄 때 끝 */
  function micPressIn() {
    if (recording.current) {
      micDownState.current = 'stopped';
      if (Date.now() - talkedAt.current >= MIN_TALK_MS) answer();
    } else {
      micDownState.current = 'started';
      listen();
    }
  }

  function micPressOut() {
    const state = micDownState.current;
    micDownState.current = 'none';
    // 휴대폰은 손가락이 오래 닿는 일이 많아 '누르면 시작, 다시 누르면 끝'으로만 쓴다
    if (!COARSE && state === 'started' && recording.current && Date.now() - talkedAt.current >= TAP_MS) {
      answer();
    }
  }

  function start() {
    guided = true;
    setStarted(true);
    say([profileHydrated && profile.onboarded ? RETURN_GUIDE : ONBOARD_GUIDE]);
  }

  /** step 1: 더 오래된 대화, -1: 더 최근 대화 */
  async function replay(step: 1 | -1) {
    if (busy.current) return;
    stopAll();
    const log = await loadLog().catch(() => []);
    if (!log.length) return say(['아직 저장된 대화가 없습니다']);
    if (cursor.current === -1) {
      cursor.current = 0;
    } else {
      cursor.current = Math.max(0, Math.min(log.length - 1, cursor.current + step));
    }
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
      a.onended = () => {
        URL.revokeObjectURL(url);
        if (playback.current !== a) return;
        setPlaying(false);
        say(['답변', ...e.reply]);
      };
      a.play().catch(() => {
        URL.revokeObjectURL(url);
        if (playback.current !== a) return;
        setPlaying(false);
        say(['녹음을 재생하지 못했습니다', ...e.reply]);
      });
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
      if (recording.current || busy.current) return;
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
    // 녹음 중이면 탭으로 종료, 말하고 있으면 탭으로 음성 멈춤
    if (recording.current) {
      if (Date.now() - talkedAt.current >= MIN_TALK_MS) void answer();
      return;
    }
    if (speaking || playing) return stopAll();
    scan();
  }

  const orb: OrbState = mode !== 'idle' ? mode : speaking || playing ? 'speaking' : 'idle';
  const status = STATUS[orb];
  const side = width < 360 ? 56 : 64;
  const stoppable = mode !== 'idle' || speaking || playing;

  return (
    <View style={[styles.screen, { backgroundColor: c.bg }]}>
      <View style={styles.top}>
        <View style={styles.pair}>
          <VoiceButton
            icon="play-skip-back"
            label="이전 대화 듣기"
            size={side}
            fill={c.surface}
            borderColor={c.border}
            onPress={() => replay(1)}
          />
          <VoiceButton
            icon="play-skip-forward"
            label="다음 대화 듣기"
            size={side}
            fill={c.surface}
            borderColor={c.border}
            onPress={() => replay(-1)}
          />
        </View>
        <View style={styles.pair}>
          <VoiceButton
            icon="stop"
            label="멈춤과 취소"
            size={side}
            fill={stoppable ? '#C40012' : c.surface}
            borderColor={stoppable ? '#FF6B6B' : c.border}
            onPress={cancel}
          />
          <VoiceButton
            icon="settings-outline"
            label="설정"
            size={side}
            fill={c.surface}
            borderColor={c.border}
            onPress={openSettings}
          />
        </View>
      </View>

      <View
        style={styles.stage}
        accessible
        accessibilityRole="button"
        accessibilityLabel="AI 쇼핑 파트너"
        accessibilityHint="길게 누르고 말하면 질문, 말하는 중 톡 누르면 멈춤, 대기 중 톡 누르면 카메라입니다"
        {...((Platform.OS === 'web'
          ? { tabIndex: 0, onKeyDown: (e: { key: string }) => { if (e.key === 'Enter' || e.key === ' ') scan(); } }
          : {}) as object)}
        accessibilityActions={[{ name: 'activate', label: '카메라로 택 인식' }, { name: 'previous', label: '지난 대화 듣기' }]}
        onAccessibilityAction={(e) => (e.nativeEvent.actionName === 'previous' ? replay(1) : scan())}
        onStartShouldSetResponder={() => true}
        onResponderTerminationRequest={() => false}
        onResponderGrant={down}
        onResponderMove={move}
        onResponderRelease={up}
        onResponderTerminate={() => {
          if (timer.current) clearTimeout(timer.current);
          if (touch.current.held) answer();
        }}
      >
        <View pointerEvents="none" style={styles.center}>
          <Orb state={orb} size={Math.min(width, 393)} />
          <Ionicons name={status.icon} size={44} color={orb === 'listening' ? c.primary : status.color} />
        </View>
      </View>

      <View style={styles.bottom}>
        <VoiceButton
          icon="images-outline"
          label="사진 불러와서 택 인식"
          size={side}
          fill={c.surface}
          borderColor={c.border}
          disabled={mode !== 'idle'}
          onPress={() => scan('library')}
        />
        <VoiceButton
          icon="camera"
          label="카메라로 택 인식"
          size={side + 12}
          color="#000000"
          fill="#FFFFFF"
          borderColor={c.border}
          disabled={mode !== 'idle'}
          onPress={() => scan()}
        />
        <VoiceButton
          icon={mode === 'listening' ? 'stop' : 'mic'}
          label={mode === 'listening' ? '말 끝내기' : '말하기. 한 번 눌러 시작하고 다시 눌러 끝'}
          size={side + 28}
          color={mode === 'listening' ? '#000000' : c.onPrimary}
          fill={mode === 'listening' ? '#FFFFFF' : c.primary}
          borderColor={c.primary}
          disabled={mode === 'thinking'}
          onPressIn={micPressIn}
          onPressOut={micPressOut}
        />
        <VoiceButton
          icon="refresh"
          label="마지막 답 다시 듣기"
          size={side}
          fill={c.surface}
          borderColor={c.border}
          disabled={mode !== 'idle'}
          onPress={repeat}
        />
      </View>

      {/* 브라우저는 한 번 누르기 전에는 소리를 낼 수 없어, 처음에는 화면 전체를 시작 버튼으로 둔다 */}
      {!started && (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="화면을 눌러 시작하면 음성 안내를 시작합니다"
          onPress={start}
          style={[styles.start, { backgroundColor: c.bg }]}
        >
          <Ionicons name="volume-high" size={120} color={c.primary} />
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
  screen: { flex: 1 },
  top: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: 12, paddingTop: 12 },
  pair: { flexDirection: 'row', gap: 8 },
  start: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center', gap: 40 },
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center', ...noSelect },
  center: { alignItems: 'center', gap: 8 },
  bottom: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 12, paddingBottom: 36 },
});
