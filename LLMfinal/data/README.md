# 데이터

과제 제출(수업 평가·재현) 용도로 모든 사진과 정답을 이 폴더에 넣었습니다.

| 폴더 | 내용 | 장수 | 라이선스 |
|---|---|---:|---|
| `tags/commons/` | Wikimedia Commons 세탁·소재 라벨 사진 | 18 | CC BY-SA / CC0 / PD (파일별로 `sources.json`에 작성자·출처) |
| `tags/web_ko/` | 웹 검색으로 모은 한국어 택·케어라벨 (호칭, 섬유 조성, 가격 등) | 112 | 원작자 저작권. 수업 평가 목적으로만 포함하며 출처 URL은 `sources.json` |
| `tags/demo/` | 시연에 쓴 실제 택 (겹친 가격택, 오리솜털 등) | 2 | 직접 촬영 |
| `garments/web/` | 매장 마네킹에 입힌 의류 (외관 설명 테스트용) | 4 | 원작자 저작권. 수업 평가 목적 |
| `synthetic/` | 합성 택 130장(`tags/`)과 정답(`labels.json`). `backend/scripts/gen_synthetic_tags.py`로 다시 만들 수 있음 | 130 | 직접 생성 |
| `labels/tags.json` | **실제 택 사진 130장**의 정답 (6항목) | 130 | - |
| `knowledge/` | 섬유 기준표 (RAG 지식) | 25 문서 | - |
| `results/` | 모델별 판독·평가 결과, 모델 비교표 | - | - |

## 정답(`labels/tags.json`)

- 키는 `폴더/파일명`(예: `web_ko/ko_23.jpg`). 값은 `brand`, `product_code`, `price_krw`, `size_label`, `composition`(`[부위, 섬유, %]` 목록), `country_of_origin`.
- 사진에 안 보이는 값은 `null`로 둡니다 (추측하지 않는 것이 평가 기준).
- 처음 37장(commons 14 + web_ko 23)은 모델 판독 초안을 사람이 사진과 대조해 만들었고, 나중에 늘린 93장은 사진을 보고 `labeled_by: "assistant"`로 직접 읽어 적었습니다. 사람 재검증이 필요한 항목이 남아 있을 수 있습니다.
- 혼용률이 없는 택(`web_ko`의 케어라벨만 있는 사진)은 `composition: []`로 두어 모델이 값을 지어내지 않는지 봅니다.

## 다시 만들기

```bash
cd backend
python scripts/run_extract.py --redo --interval 0      # 실제 택 사진 판독 (엘리스 Qwen 필요)
python scripts/eval_extract.py                         # 정답과 비교
python scripts/gen_synthetic_tags.py                   # 합성 택 130장 생성 (선택)
python scripts/eval_synthetic.py                       # 합성 택 평가
```

## 정답 파일의 보조 키 (`labels/tags.json`)

- `<필드>_alt`: 같은 라벨에 사이즈 표기가 둘 이상일 때 인정할 다른 표기 (예: `size_label_alt`)
- `brand_ko`: 브랜드를 한글로 옮긴 표기·정식 이름·문장부호 차이. 엄격 채점(헤드라인 93%)에는 쓰지 않고, 보조 지표(브랜드 88%, 평균 94.6%)에만 쓴다.
- `adjudicated` / `review2`: 모델과 어긋나 사진을 다시 보고 정답을 고친 항목과 그 메모. 정답 오류는 모두 14건 수정.
