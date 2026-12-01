#!/usr/bin/env python3
"""lv2 문제 중 짧은 해설(<400자)을 Opus로 상세 보강
사용법: python3 upgrade_lv2_short.py
"""
import json, os, sys, time, re
import urllib.request, ssl

API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-4-6"
MIN_LEN = 400  # 이 미만인 lv2 해설을 보강 대상으로 설정

QUESTIONS_FILE = "questions.js"
PROGRESS_FILE = "exp_upgrade_lv2_opus.json"

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
sys.stdout = open(sys.stdout.fileno(), 'w', buffering=1)


def call_api(prompt, retries=3):
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 2500,
        "messages": [{"role": "user", "content": prompt}]
    }).encode()
    req = urllib.request.Request(API_URL, data=body, method='POST')
    req.add_header('x-api-key', API_KEY)
    req.add_header('anthropic-version', '2023-06-01')
    req.add_header('content-type', 'application/json')
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=90) as resp:
                data = json.loads(resp.read().decode())
                return data['content'][0]['text']
        except Exception as e:
            if attempt < retries - 1:
                print(f"  ⚠️ 재시도 {attempt+1}: {e}")
                time.sleep((attempt + 1) * 5)
            else:
                raise


def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_progress(progress):
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(progress, f, ensure_ascii=False, indent=2)


def get_answer_text(q):
    if q.get('answerType') == 'choice':
        ans = q.get('answer', 0)
        if isinstance(ans, int) and 1 <= ans <= 5:
            return f"정답: {ans}번 (①②③④⑤"[ans] + ")"
        return str(ans)
    return str(q.get('answer', ''))


def build_prompt(q):
    problem_text = q.get('problem', q.get('passage', ''))[:800]
    answer_text = get_answer_text(q)
    old_exp = q.get('explanation', '')
    qtype = q.get('type', '')
    exam_info = f"{q.get('year','')} {q.get('exam','')} {q.get('questionNum','')}번"

    return f"""아래 수능 수학 문제의 짧은 풀이를 학생이 이해하기 쉽도록 단계별로 풀어써주세요.
새로 풀지 말고, 기존 풀이의 각 단계를 왜 그렇게 되는지 학생 눈높이에서 자세히 설명하세요.

[시험 정보]
{exam_info} | 유형: {qtype}

[문제]
{problem_text}

[정답]
{answer_text}

[기존 풀이 — 이것을 학생이 이해하기 쉽게 풀어쓰세요]
{old_exp}

아래 형식으로 작성하세요. HTML 형식(<br/>)과 KaTeX 수식($...$, $$...$$)을 사용하세요. 해설만 출력하세요:

**[핵심 개념]**<br/>이 문제에 필요한 개념과 공식을 쉽게 설명<br/><br/>**[풀이]**<br/>**Step 1:** (왜 이렇게 하는지 이유 포함)<br/><br/>**Step 2:** ...<br/><br/>...<br/><br/>**[오답 분석]**<br/>자주 하는 실수나 헷갈리는 포인트 설명<br/><br/>**[핵심 포인트]**<br/>기억할 핵심 1~2줄"""


def apply_and_save(questions, progress):
    applied = 0
    for q in questions:
        qid = q.get('_qid', '')
        if qid in progress:
            q['explanation'] = progress[qid]
            applied += 1
    js = 'const QUESTION_BANK = ' + json.dumps(questions, ensure_ascii=False, indent=2) + ';\n'
    with open(QUESTIONS_FILE, 'w') as f:
        f.write(js)
    print(f"✅ questions.js 업데이트: {applied}문제 해설 보강 완료")


def main():
    with open(QUESTIONS_FILE, 'r') as f:
        c = f.read()
    questions = json.loads(c[c.find('['):c.rfind(']')+1])

    # lv2 중 짧은 해설 필터
    targets = [q for q in questions if q.get('difficulty') == 'lv2' and len(q.get('explanation', '')) < MIN_LEN]
    progress = load_progress()

    remaining = [q for q in targets if q.get('_qid', '') not in progress]
    done = len(targets) - len(remaining)
    total = len(targets)

    print(f"🎯 lv2 짧은 해설 보강 대상: {total}문제")
    print(f"   완료: {done} | 남은: {len(remaining)}")
    print(f"   모델: {MODEL}\n")

    if not remaining:
        print("✅ 모든 보강 완료! questions.js에 반영합니다.")
        apply_and_save(questions, progress)
        return

    success = 0
    fail = 0
    start_time = time.time()

    for idx, q in enumerate(remaining):
        num = done + idx + 1
        qid = q.get('_qid', f'Q-{idx}')
        old_len = len(q.get('explanation', ''))

        prompt = build_prompt(q)

        try:
            text = call_api(prompt)
            if text and len(text) > 300:
                progress[qid] = text.strip()
                success += 1
                elapsed = time.time() - start_time
                rate = (idx + 1) / elapsed * 60 if elapsed > 0 else 0
                eta = (len(remaining) - idx - 1) / (rate / 60) if rate > 0 else 0
                print(f"  ✅ [{num}/{total}] {qid} | {old_len}자 → {len(text)}자 | {rate:.0f}/분 | ETA:{eta/60:.0f}분")
            else:
                fail += 1
                print(f"  ❌ [{num}/{total}] {qid} | 응답 너무 짧음 ({len(text) if text else 0}자)")
        except Exception as e:
            fail += 1
            print(f"  ❌ [{num}/{total}] {qid} | 오류: {e}")

        if (idx + 1) % 20 == 0:
            save_progress(progress)
            print(f"  💾 중간 저장 ({len(progress)}/{total})")

        time.sleep(1)  # Sonnet rate limit

    save_progress(progress)
    print(f"\n📊 성공: {success} | 실패: {fail} | 완료: {len(progress)}/{total}")
    apply_and_save(questions, progress)


if __name__ == '__main__':
    main()
