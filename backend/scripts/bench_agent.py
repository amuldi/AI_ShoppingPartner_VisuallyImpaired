"""대화 에이전트(ReAct 도구 호출) 모델 비교: 질문마다 첫 단계에서 올바른 도구를 고르는지 + 응답 시간.

사용법 (backend 폴더에서):
  .venv/bin/python -m scripts.bench_agent --model qwen3.5:9b
결과: data/results/agent_<모델>.json
실제 검색(SerpAPI) 비용을 쓰지 않도록 첫 단계의 도구 선택만 채점하고, 도구 없이 답해야 하는 질문은 답변 형식도 본다.
"""
import argparse
import json
import re
import time

from google.genai import types

from app.config import ROOT_DIR, TASK_MODELS
from app.schemas import ChatRequest, UserProfile
from app.services.agent import SYSTEM_PROMPT, TOOLS, _context_block
from app.services.llm import generate

ONBOARDED = UserProfile(onboarded=True, height_cm=175, weight_kg=70, body_type="보통 체형",
                        preferred_styles=["츄리닝", "부드럽고 편한 옷"])
# (질문, 기대 도구(None이면 도구 없이 답해야 함), 온보딩 여부)
CASES = [
    ("나 키 175에 몸무게 70이고 츄리닝이나 부드럽고 편한 옷 좋아해. 기억해 줘.", "manage_user_profile", False),
    ("요즘 유행하는 옷 뭐야?", "search_fashion_trends", True),
    ("나 무신사 매장이야. 내 체형에 맞는 요즘 잘 팔리는 옷 찾아줘.", "search_fashion_trends", True),
    ("노스페이스 매장인데 경량패딩이 25만 원이래. 온라인에서 사면 얼마야?", "lookup_online_price", True),
    ("울이랑 폴리에스터 중에 보풀이 덜 생기는 건 뭐야?", "search_fiber_knowledge", True),
    ("지금까지 본 옷 중에 예산 안에 있는 것만 알려 줘.", "list_seen_garments", True),
    ("1번이랑 2번 옷 비교해 줘.", "compare_garments", True),
    ("예산을 30만 원으로 바꾸면 점수가 어떻게 돼?", "recalculate_with_prefs", True),
    ("무신사 스탠다드 스웨트 팬츠 성분이 뭐야?", "search_product_materials", True),
    ("고마워, 덕분에 쇼핑 잘했어!", None, True),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=TASK_MODELS["chat_agent"])
    args = ap.parse_args()
    rows, hit, lat = [], 0, []
    for i, (msg, want, onboarded) in enumerate(CASES):
        req = ChatRequest(session_id="bench", message=msg, user_profile=ONBOARDED if onboarded else None,
                          history=[{"brand": "A"}, {"brand": "B"}])
        config = types.GenerateContentConfig(
            system_instruction=f"{SYSTEM_PROMPT}\n\n{_context_block(req)}", temperature=0.2, tools=[TOOLS],
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )
        contents = [types.Content(role="user", parts=[types.Part.from_text(text=msg)])]
        t0 = time.perf_counter()
        try:
            resp, used = generate(contents, config, args.model, retries=0)
            got = [c.name for c in resp.function_calls or []]
            text = (resp.text or "").strip()
            err = None
        except Exception as e:
            got, text, used, err = [], "", args.model, f"{type(e).__name__}: {str(e)[:150]}"
        dt = round(time.perf_counter() - t0, 2)
        if want is None:
            ok = not got and bool(text) and not re.search(r"[*#]|^\s*-", text, re.M)
        else:
            ok = want in got
        hit += ok
        lat.append(dt)
        rows.append({"message": msg, "expected": want, "got": got, "ok": ok, "latency_s": dt,
                     "reply": text[:300], "model": used, "error": err})
        print(f"{'OK ' if ok else 'XX '} {dt:6.2f}s  기대={want}  호출={got}  {text[:60]!r}")
    out = ROOT_DIR / "data" / "results" / f"agent_{args.model}.json"
    summary = {"model": args.model, "tool_accuracy": hit / len(CASES), "hit": hit, "n": len(CASES),
               "avg_latency_s": round(sum(lat) / len(lat), 2)}
    out.write_text(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=1))
    print(f"\n{args.model}: 도구 선택 {hit}/{len(CASES)}  평균 {summary['avg_latency_s']}s  → {out}")


if __name__ == "__main__":
    main()
