import { Image, StyleSheet, Text, View } from 'react-native';

import { BigButton } from '@/components/BigButton';
import { Card } from '@/components/Card';
import { Screen } from '@/components/Screen';
import { Touchable } from '@/components/Touchable';
import { say } from '@/lib/speech';
import { useStore } from '@/lib/store';
import { font, radius, useTheme } from '@/lib/theme';
import type { HistoryItem } from '@/lib/types';

const won = (n: number) => `${n.toLocaleString('ko-KR')}원`;

// 예산 안의 옷을 먼저, 그 안에서 점수 높은 순. 예산을 넘는 옷은 뒤로.
function rank(items: HistoryItem[]) {
  return [...items].sort((a, b) => {
    const over = (x: HistoryItem) => (x.within_budget === false ? 1 : 0);
    return over(a) - over(b) || (b.total ?? -1) - (a.total ?? -1);
  });
}

function summary(item: HistoryItem, i: number) {
  const parts = [`${i + 1}위, ${item.title}`];
  if (item.total != null) parts.push(`${item.total}점`);
  if (item.price_krw) parts.push(`가격 ${won(item.price_krw)}`);
  if (item.within_budget === false) parts.push('예산 초과');
  if (item.lowest) parts.push(`온라인 최저가 ${won(item.lowest.price_krw)}`);
  return parts.join(', ');
}

export default function HistoryScreen() {
  const c = useTheme();
  const { history, clearHistory, prefs } = useStore();
  const ranked = rank(history);

  return (
    <Screen subtitle={prefs.budget_krw ? `예산 ${won(prefs.budget_krw)} 기준` : '예산을 정하지 않았어요'} title="본 옷">
      {!ranked.length ? (
        <Card style={styles.empty}>
          <Image source={require('../../assets/illust/hanger.png')} style={{ width: 120, height: 120, backgroundColor: '#FFFFFF', borderRadius: 16 }} />
          <Text style={[styles.emptyText, { color: c.text }]}>아직 본 옷이 없어요.{'\n'}택을 찍으면 여기에 쌓여요.</Text>
        </Card>
      ) : (
        <>
          <BigButton label="순위 듣기" icon="volume-high" hint="본 옷을 점수순으로 다섯 벌까지 읽어 줍니다."
            onPress={() => say([prefs.budget_krw ? `예산 ${won(prefs.budget_krw)} 기준입니다` : '예산을 정하지 않았습니다', ...ranked.slice(0, 5).map(summary)])} />
          {ranked.map((item, i) => {
            const over = item.within_budget === false;
            return (
              <Touchable key={item.id} label={summary(item, i)} hint="이 옷의 안내를 다시 읽어 줍니다." onPress={() => say(item.speech)}
                style={[styles.item, { backgroundColor: c.surface, borderColor: c.border }]}>
                <View style={[styles.rank, { backgroundColor: i === 0 && !over ? c.mark : c.surface, borderColor: c.border }]}>
                  <Text style={[styles.rankText, { color: i === 0 && !over ? '#000000' : c.text }]}>{i + 1}</Text>
                </View>
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={[styles.title, { color: c.text }]} numberOfLines={2}>{item.title}</Text>
                  <Text style={[styles.meta, { color: over ? c.danger : c.sub }]}>
                    {[item.price_krw ? won(item.price_krw) : '가격 없음', over ? '예산 초과' : null].filter(Boolean).join(' · ')}
                  </Text>
                </View>
                <Text style={[styles.score, { color: c.primary }]}>{item.total ?? '–'}<Text style={[styles.unit, { color: c.sub }]}>점</Text></Text>
              </Touchable>
            );
          })}
          <BigButton label="목록 지우기" icon="trash" variant="ghost" hint="본 옷 목록을 모두 지웁니다."
            onPress={() => { clearHistory(); say(['목록을 지웠습니다']); }} />
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  empty: { alignItems: 'center', paddingVertical: 40 },
  emptyText: { fontSize: font.body, lineHeight: 34, textAlign: 'center' },
  item: { flexDirection: 'row', alignItems: 'center', gap: 14, padding: 16, borderRadius: radius.tile, borderWidth: 1.5, minHeight: 96 },
  rank: { width: 52, height: 52, borderRadius: 26, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  rankText: { fontSize: font.button, fontWeight: '700' },
  title: { fontSize: font.body, fontWeight: '600', lineHeight: 32 },
  meta: { fontSize: font.small, fontWeight: '600' },
  score: { fontSize: 40, fontWeight: '700', letterSpacing: -1 },
  unit: { fontSize: font.small, fontWeight: '700' },
});
