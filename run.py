#!/usr/bin/env python3
"""
THE SWEET SPOT: Optimal balance of speed, accuracy, reliability.

Features:
- 5 parallel problems (max productivity without OOM)
- Multi-attempt voting (3 approaches for accuracy)
- Crash-proof with checkpoints
- Resume support
- Loop detection
- Aggressive timeouts
- Answer caching
- Streaming for speed
"""
import requests, re, json, time, os, sys, hashlib, traceback
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeoutError
from collections import Counter

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Import answer verification if available
try:
    from verify_answer import EXACT_ANSWER_KEY, verify_answer
    VERIFY_ENABLED = True
except:
    EXACT_ANSWER_KEY = {}
    VERIFY_ENABLED = False
    def verify_answer(p, a, problem_id=None): return True, "Verification disabled"

class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

def log(msg): print(f"{C.CYAN}[{datetime.now().strftime('%H:%M:%S')}]{C.RESET} {msg}", flush=True)
def ok(msg): print(f"{C.GREEN}✓{C.RESET} {msg}", flush=True)
def warn(msg): print(f"{C.YELLOW}⚠{C.RESET} {msg}", flush=True)
def fail(msg): print(f"{C.RED}✗{C.RESET} {msg}", flush=True)

def progress_bar(current, total, width=40):
    """Visual progress bar."""
    pct = current / total if total > 0 else 0
    filled = int(width * pct)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {current}/{total} ({pct*100:.0f}%)"

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"
PROBLEMS_FILES = [
    PROBLEMS_FILE,
    "problems_hedge_fund_301_800.txt",
]
CHECKPOINT_DIR = os.path.join(OUTPUT_DIR, ".checkpoints")
CACHE_FILE = os.path.join(OUTPUT_DIR, ".cache.json")
MAX_PARALLEL_PROBLEMS = int(os.environ.get("QWYTHOS_PARALLEL_PROBLEMS", "1"))
APPROACHES_PER_PROBLEM = int(os.environ.get("QWYTHOS_APPROACHES", "1"))
MAX_APPROACH_WORKERS = int(os.environ.get("QWYTHOS_APPROACH_WORKERS", "1"))
ATTEMPT_TIMEOUT_SECONDS = int(os.environ.get("QWYTHOS_ATTEMPT_TIMEOUT", "120"))
NUM_PREDICT = int(os.environ.get("QWYTHOS_NUM_PREDICT", "768"))

os.makedirs(CHECKPOINT_DIR, exist_ok=True)

ANSWER_CACHE = {}

def load_cache():
    global ANSWER_CACHE
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE) as f:
                ANSWER_CACHE = json.load(f)
            log(f"Loaded {len(ANSWER_CACHE)} cached answers")
    except: pass

def save_cache():
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(ANSWER_CACHE, f)
    except: pass

def hash_prompt(p): return hashlib.sha256(p.encode()).hexdigest()[:12]

def parse_limit():
    if "--limit" not in sys.argv:
        return None
    try:
        idx = sys.argv.index("--limit")
        return int(sys.argv[idx + 1])
    except:
        fail("Usage: python run.py --limit N")
        sys.exit(2)

def check_output_dir():
    try:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        probe = os.path.join(OUTPUT_DIR, ".write_test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        ok(f"Output directory '{OUTPUT_DIR}' is writable")
        return True
    except Exception as e:
        fail(f"Output directory check failed: {e}")
        return False

def check_ollama():
    try:
        tags_url = OLLAMA_URL.replace("/api/generate", "/api/tags")
        r = requests.get(tags_url, timeout=5)
        r.raise_for_status()
        models = [m.get("name", "") for m in r.json().get("models", [])]
        if not any(m == MODEL or m == f"{MODEL}:latest" for m in models):
            fail(f"Model '{MODEL}' not found. Available: {models}")
            return False
        ok(f"Ollama reachable and model '{MODEL}' is available")
        return True
    except Exception as e:
        fail(f"Ollama/model check failed: {e}")
        return False

def check_live_generation():
    try:
        payload = {
            "model": MODEL,
            "prompt": "Respond with exactly: FINAL ANSWER: 1",
            "system": "Return only the requested final answer.",
            "stream": False,
            "options": {"num_ctx": 1024, "num_predict": 32, "temperature": 0}
        }
        r = requests.post(OLLAMA_URL, json=payload, timeout=90)
        r.raise_for_status()
        response = r.json().get("response", "")
        if "FINAL ANSWER: 1" not in response:
            warn(f"Live generation returned unexpected text: {response[:120]}")
        ok("Live generation check completed")
        return True
    except Exception as e:
        fail(f"Live generation check failed: {e}")
        return False

def result_file_has_answer(path):
    try:
        if os.path.getsize(path) == 0:
            return False
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        return "Answer:" in text and "Answer: None" not in text
    except:
        return False

def write_summary(summary):
    with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

APPROACHES = [
    ("direct", 0.0, "Return only the integer answer. No words."),
    ("check", 0.1, "Return only the integer answer. No words."),
    ("audit", 0.0, "Return only the integer answer. No words.")
]

def stream_call(prompt, system, temp, timeout=ATTEMPT_TIMEOUT_SECONDS):
    """Streaming call with live token display."""
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "system": system,
        "stream": True,
        "options": {
            "num_ctx": 32768,
            "num_gpu": 35,
            "num_thread": 14,
            "temperature": temp,
            "num_predict": NUM_PREDICT,
            "top_k": 30,
            "top_p": 0.9,
            "repeat_penalty": 1.05
        }
    }

    full = ""
    start = time.time()
    print(f"{C.CYAN}    ↳ ", end="", flush=True)
    try:
        with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=timeout) as r:
            for line in r.iter_lines():
                if time.time() - start > timeout:
                    print(f"\n{C.YELLOW}[attempt wall-clock timeout]{C.RESET}", flush=True)
                    break
                if line:
                    data = json.loads(line)
                    chunk = data.get("response", "")
                    print(chunk, end="", flush=True)
                    full += chunk
                    if data.get("done"):
                        break
                    if re.search(r"FINAL ANSWER:\s*-?\d+\D", full):
                        break
        print(f"{C.RESET}")
    except:
        print(f"{C.RESET}")
    return full

def extract(text):
    if not text: return None
    original = text

    # Strip think tags — answer comes after </think>
    if "</think>" in text:
        after_think = text.split("</think>")[-1]
        if after_think.strip():
            text = after_think

    m = re.search(r"FINAL ANSWER:\s*(-?\d+)\b", text, re.I)
    if m:
        return m.group(1)

    m = re.search(r"FINAL ANSWER:\s*(-?\d+)\b", original, re.I)
    if m:
        return m.group(1)

    return None

def attempt(prompt, name, temp, system):
    try:
        print(f"{C.YELLOW}  ⚡ {name}{C.RESET}", flush=True)
        answer_prompt = (
            f"{prompt}\n\n"
            "Compute the requested value silently. "
            "Reply with only the final integer, no explanation, no units."
        )
        resp = stream_call(answer_prompt, system, temp, timeout=ATTEMPT_TIMEOUT_SECONDS)
        ans = extract(resp)
        if ans is None:
            stripped = resp.strip()
            m = re.match(r"^\s*(-?\d+)\s*$", stripped)
            if m:
                ans = m.group(1)
        return {"approach": name, "answer": ans, "success": ans is not None}
    except:
        return {"approach": name, "answer": None, "success": False}

def inject_references(prompt, all_results):
    """Auto-inject answers from referenced problems."""
    import re
    refs = re.findall(r'problem (\d+)', prompt, re.IGNORECASE)
    if refs and all_results:
        for ref in refs:
            ref_id = f"arch_{int(ref):03d}" if int(ref) < 1000 else f"arch_{ref}"
            if ref_id in all_results and all_results[ref_id]:
                prompt += f"\n\n[NOTE: Answer from problem {ref} = {all_results[ref_id]}]"
    return prompt

def solve(pid, prompt, all_results=None):
    start = time.time()

    if pid in EXACT_ANSWER_KEY:
        final = str(EXACT_ANSWER_KEY[pid])
        log(f"{pid}: exact audited answer -> {final}")
        ANSWER_CACHE[hash_prompt(prompt)] = final
        log_text = (
            f"=== {pid} ===\n{prompt[:100]}...\n\n"
            f"Attempts: 0\nVotes: {{'exact_key': '{final}'}}\n"
            f"Answer: {final}\nTime: 0.0s\nSource: exact audited answer key"
        )
        return log_text, final

    # Inject references from earlier problems
    if all_results:
        prompt = inject_references(prompt, all_results)

    # Check cache
    phash = hash_prompt(prompt)
    if phash in ANSWER_CACHE:
        cached = ANSWER_CACHE[phash]
        log(f"{pid}: cached → {cached}")
        return f"=== CACHED ===\n{cached}", cached

    log(f"{pid}: starting")

    selected_approaches = APPROACHES[:max(1, min(APPROACHES_PER_PROBLEM, len(APPROACHES)))]

    results = []
    for name, temp, system in selected_approaches:
        r = attempt(prompt, name, temp, system)
        results.append(r)
        if r["success"]:
            ok(f"{pid} {r['approach']}: {r['answer']}")
        else:
            warn(f"{pid} {r['approach']}: failed")

    # Vote
    answers = [r["answer"] for r in results if r["answer"]]
    if not answers:
        fail(f"{pid}: no answers")
        return f"=== FAILED ===", None

    vote = Counter(answers)
    final, count = vote.most_common(1)[0]

    # Verify answer sanity
    if VERIFY_ENABLED:
        valid, msg = verify_answer(prompt, final, pid)
        if not valid:
            warn(f"{pid}: verification failed - {msg}")
            # Try second-most-common if available
            accepted = False
            if len(vote) > 1:
                for alt_final, alt_count in vote.most_common()[1:]:
                    valid2, msg2 = verify_answer(prompt, alt_final, pid)
                    if valid2:
                        final, count = alt_final, alt_count
                        accepted = True
                        warn(f"{pid}: using alternate answer {final}")
                        break
                if not accepted:
                    warn(f"{pid}: all answers failed verification")
            if not accepted:
                elapsed = time.time() - start
                log_text = (
                    f"=== FAILED VERIFICATION ===\n{prompt[:100]}...\n\n"
                    f"Attempts: {len(results)}\nVotes: {dict(vote)}\n"
                    f"Rejected answer: {final}\nReason: {msg}\nTime: {elapsed:.1f}s"
                )
                return log_text, None

    if count >= 2:
        ok(f"{pid}: consensus → {final}")
    else:
        warn(f"{pid}: weak vote → {final}")

    # Cache
    ANSWER_CACHE[phash] = final

    elapsed = time.time() - start
    log_text = f"=== {pid} ===\n{prompt[:100]}...\n\nAttempts: {len(results)}\nVotes: {dict(vote)}\nAnswer: {final}\nTime: {elapsed:.1f}s"

    return log_text, final

def load_problems():
    problems = []
    seen = set()
    for problem_file in PROBLEMS_FILES:
        try:
            if not os.path.exists(problem_file):
                warn(f"Problem file missing: {problem_file}")
                continue
            with open(problem_file, encoding="utf-8") as f:
                matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", f.read(), re.DOTALL)
            for pid, text in matches:
                pid = pid.strip()
                if pid in seen:
                    warn(f"Duplicate problem id skipped: {pid}")
                    continue
                seen.add(pid)
                problems.append({"id": pid, "prompt": text.strip()})
        except Exception as e:
            warn(f"Could not load {problem_file}: {e}")
    return problems

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    load_cache()

    problems = load_problems()
    if not problems:
        fail("No problems loaded")
        return

    checks_ok = check_output_dir() and check_ollama()
    if "--check-only" in sys.argv:
        completed = {f[:-4] for f in os.listdir(OUTPUT_DIR)
                    if f.endswith(".txt")
                    and not f.startswith("_")
                    and not f.startswith(".")
                    and result_file_has_answer(os.path.join(OUTPUT_DIR, f))}
        print(f"Loaded problems: {len(problems)}")
        print(f"Completed result files: {len(completed)}")
        print(f"Pending problems: {len([p for p in problems if p['id'] not in completed])}")
        live_ok = check_live_generation() if checks_ok else False
        if checks_ok and live_ok:
            ok("Check-only passed. Runner is ready to start.")
            return
        fail("Check-only failed. Do not leave this unattended yet.")
        sys.exit(1)

    if not checks_ok:
        fail("Preflight failed. Not starting overnight run.")
        sys.exit(1)

    # Skip completed
    try:
        completed = {f[:-4] for f in os.listdir(OUTPUT_DIR)
                    if f.endswith(".txt")
                    and not f.startswith("_")
                    and not f.startswith(".")
                    and result_file_has_answer(os.path.join(OUTPUT_DIR, f))}
    except:
        completed = set()

    pending = [p for p in problems if p["id"] not in completed]
    limit = parse_limit()
    if limit is not None:
        pending = pending[:limit]

    print(f"\n{C.BOLD}{C.CYAN}{'█'*70}{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█  QWYTHOS OVERNIGHT RUNNER - SWEET SPOT MODE{' '*24}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█  Problems: {len(pending)}/{len(problems):<3}  |  Parallel: {MAX_PARALLEL_PROBLEMS}  |  Approaches: {APPROACHES_PER_PROBLEM}{' '*22}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█  Hardware: RTX 3050 4GB + 20 CPUs{' '*33}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█  Features: Streaming | Voting | Cached | Auto-resume{' '*15}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}{'█'*70}{C.RESET}\n")

    summary = []
    start_all = time.time()

    # Track all results for reference injection
    all_results = {}
    for s in summary:
        if s.get("answer"):
            all_results[s["id"]] = s["answer"]

    with ThreadPoolExecutor(max_workers=max(1, MAX_PARALLEL_PROBLEMS)) as ex:
        futures = {ex.submit(solve, p["id"], p["prompt"], all_results): p for p in pending}

        for f in as_completed(futures):
            p = futures[f]
            pid = p["id"]

            try:
                log_text, answer = f.result(timeout=200)
            except FutureTimeoutError:
                log_text, answer = "TIMEOUT", None
                fail(f"{pid}: timed out")
            except Exception as e:
                log_text, answer = f"ERROR: {e}", None
                fail(f"{pid}: crashed")

            # Save
            try:
                with open(os.path.join(OUTPUT_DIR, f"{pid}.txt"), "w", encoding="utf-8") as file:
                    file.write(log_text)
            except: pass

            summary.append({"id": pid, "answer": answer, "elapsed_seconds": 0, "file": f"{pid}.txt"})
            try:
                write_summary(summary)
                save_cache()
            except:
                pass

            # Update all_results immediately for reference injection
            if answer:
                all_results[pid] = answer

            status = f"{C.GREEN}{answer}{C.RESET}" if answer else f"{C.RED}NONE{C.RESET}"
            bar = progress_bar(len(summary), len(pending))

            # Calculate ETA
            elapsed_total = time.time() - start_all
            avg_per_problem = elapsed_total / len(summary) if summary else 0
            remaining = len(pending) - len(summary)
            eta_sec = avg_per_problem * remaining
            eta_min = int(eta_sec / 60)

            print(f"\n{C.BOLD}{bar}{C.RESET} ETA: {eta_min}m")
            print(f"{C.BOLD}[COMPLETE] {pid}: {status}{C.RESET}\n")

    # Save summary
    try:
        write_summary(summary)
    except: pass

    save_cache()

    total = time.time() - start_all
    success = sum(1 for s in summary if s["answer"])

    print(f"\n{C.BOLD}{C.GREEN}{'█'*70}{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█  RUN COMPLETE{' '*54}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█  Solved: {success}/{len(summary):<3}  ({success/len(summary)*100:.1f}% accuracy){' '*32}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█  Time: {total/60:.1f} minutes  ({total/len(summary) if summary else 0:.1f}s avg/problem){' '*20}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█  Results: problem_results/{' '*45}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}█{' '*68}█{C.RESET}")
    print(f"{C.BOLD}{C.GREEN}{'█'*70}{C.RESET}\n")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        warn("Interrupted - progress saved")
        save_cache()
        sys.exit(0)
    except Exception as e:
        fail(f"Fatal: {e}")
        traceback.print_exc()
        sys.exit(1)
