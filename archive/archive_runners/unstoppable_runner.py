#!/usr/bin/env python3
"""
UNSTOPPABLE MODE: Crash-proof + loop-proof + maximum productivity.

Guarantees:
1. Never crashes (graceful degradation everywhere)
2. Never gets stuck (strict timeouts, loop detection, forced randomization)
3. Always produces SOME answer (extracts from partial results)
4. Maximum hardware utilization (4 parallel problems, async personalities)
5. Progress saved continuously (can resume from any crash)
"""
import requests, subprocess, re, json, time, os, sys, random, signal, traceback
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeoutError
from collections import Counter
import hashlib

class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    MAGENTA = "\033[95m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

def log(msg):
    try: print(f"{C.CYAN}[{datetime.now().strftime('%H:%M:%S')}]{C.RESET} {msg}")
    except: pass

def warn(msg):
    try: print(f"{C.YELLOW}[WARN]{C.RESET} {msg}")
    except: pass

def ok(msg):
    try: print(f"{C.GREEN}[OK]{C.RESET} {msg}")
    except: pass

def fail(msg):
    try: print(f"{C.RED}[FAIL]{C.RESET} {msg}")
    except: pass

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"
CHECKPOINT_DIR = os.path.join(OUTPUT_DIR, ".checkpoints")

# Create checkpoint dir
try:
    os.makedirs(CHECKPOINT_DIR, exist_ok=True)
except:
    pass

PERSONALITIES = {
    "imposter": """Mathematician with imposter syndrome. Re-derive from first principles. Triple-check everything. FINAL ANSWER: [integer]""",
    "adhd": """ADHD mathematician. Hyperfocus bursts. Try weird angles. Pattern recognition優れた. FINAL ANSWER: [integer]""",
    "savant": """Computational savant. Code first, explain never. Pure execution. FINAL ANSWER: [integer]""",
    "skeptic": """Paranoid skeptic. Attack every answer. Test edge cases. FINAL ANSWER: [integer]""",
    "random": """Random mathematician. Use randomness and Monte Carlo. FINAL ANSWER: [integer]"""
}

def save_checkpoint(pid, data):
    """Save progress continuously."""
    try:
        checkpoint_path = os.path.join(CHECKPOINT_DIR, f"{pid}.json")
        with open(checkpoint_path, "w") as f:
            json.dump(data, f)
    except Exception as e:
        warn(f"Checkpoint save failed: {e}")

def load_checkpoint(pid):
    """Load previous progress."""
    try:
        checkpoint_path = os.path.join(CHECKPOINT_DIR, f"{pid}.json")
        if os.path.exists(checkpoint_path):
            with open(checkpoint_path) as f:
                return json.load(f)
    except:
        pass
    return None

def call_model_bulletproof(prompt, system_prompt, temp=0.5, timeout=120):
    """Bulletproof model call with retries and fallbacks."""
    for attempt in range(3):
        try:
            payload = {
                "model": MODEL,
                "prompt": prompt,
                "system": system_prompt,
                "stream": False,
                "options": {
                    "num_ctx": 32768,
                    "num_gpu": 35,
                    "num_thread": 16,
                    "temperature": temp,
                    "num_predict": 4096,
                    "top_k": 40,
                    "top_p": 0.92,
                    "repeat_penalty": 1.05
                }
            }

            r = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
            if r.status_code == 200:
                return r.json().get("response", "")
            else:
                warn(f"HTTP {r.status_code}, attempt {attempt+1}/3")

        except requests.exceptions.Timeout:
            warn(f"Timeout on attempt {attempt+1}/3")
            timeout = int(timeout * 1.5)  # increase timeout
        except requests.exceptions.ConnectionError:
            warn(f"Connection error, attempt {attempt+1}/3")
            time.sleep(2)
        except Exception as e:
            warn(f"Error: {e}, attempt {attempt+1}/3")

        if attempt < 2:
            time.sleep(1)

    return f"[ERROR: All 3 attempts failed]"

def extract_answer(text):
    """Extract answer with multiple fallback patterns."""
    if not text or len(text) < 5:
        return None

    patterns = [
        r"FINAL ANSWER:\s*(-?\d+)",
        r"(?:answer|result|sum)\s*(?:is|=|:)\s*(-?\d+)",
        r"=\s*(-?\d+)\s*(?:\n|$)",
        r"\\boxed\{(-?\d+)\}",
        r"(?:^|\n)\s*(-?\d+)\s*(?:\n|$)"
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)

    # Last resort: find any integer in last 200 chars
    try:
        tail = text[-200:]
        numbers = re.findall(r"(-?\d+)", tail)
        if numbers:
            return numbers[-1]
    except:
        pass

    return None

def hash_response(text):
    """Hash response to detect loops."""
    try:
        return hashlib.md5(text.encode()).hexdigest()[:8]
    except:
        return str(random.randint(0, 999999))

def personality_attempt(prompt, personality_name, temp, timeout=90):
    """Single personality attempt with bulletproof wrapper."""
    try:
        system_prompt = PERSONALITIES.get(personality_name, PERSONALITIES["random"])
        response = call_model_bulletproof(prompt, system_prompt, temp, timeout)
        answer = extract_answer(response)
        response_hash = hash_response(response)
        return {
            "personality": personality_name,
            "response": response[:500],  # truncate for memory
            "answer": answer,
            "hash": response_hash,
            "success": answer is not None
        }
    except Exception as e:
        warn(f"{personality_name} crashed: {e}")
        return {
            "personality": personality_name,
            "response": f"ERROR: {e}",
            "answer": None,
            "hash": "error",
            "success": False
        }

def unstoppable_solve(pid, prompt):
    """Unstoppable solver with full crash + loop immunity."""
    log(f"\n{'='*70}")
    log(f"UNSTOPPABLE: {pid}")
    log(f"{'='*70}")

    start_time = time.time()
    max_time = 600  # 10 min hard cap per problem

    full_log = [
        f"=== {pid} ===",
        f"Started: {datetime.now().isoformat()}",
        f"\nPROMPT:\n{prompt}\n",
        "-"*70
    ]

    # Check for resume
    checkpoint = load_checkpoint(pid)
    if checkpoint:
        log(f"Resuming from checkpoint with {len(checkpoint.get('attempts', []))} previous attempts")
        all_attempts = checkpoint.get('attempts', [])
    else:
        all_attempts = []

    seen_hashes = set(a.get('hash') for a in all_attempts if a.get('hash'))

    # ROUND 1: Parallel personality barrage
    round_num = 0
    max_rounds = 3

    while round_num < max_rounds and time.time() - start_time < max_time:
        round_num += 1
        log(f"[ROUND {round_num}] Deploying personalities...")

        # Vary personalities and temps to avoid loops
        if round_num == 1:
            personalities = ["imposter", "adhd", "savant", "skeptic"]
            temps = [0.4, 0.6, 0.4, 0.3]
        elif round_num == 2:
            personalities = ["adhd", "random", "imposter", "savant"]
            temps = [0.8, 0.9, 0.5, 0.4]  # higher temps to escape loop
        else:
            personalities = ["random", "random", "adhd", "skeptic"]
            temps = [0.95, 0.85, 0.75, 0.4]  # max randomness

        round_results = []
        timeout_per = max(60, int((max_time - (time.time() - start_time)) / len(personalities)))

        # Async personality execution with timeout
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {}
            for p, t in zip(personalities, temps):
                future = executor.submit(personality_attempt, prompt, p, t, timeout_per)
                futures[future] = p

            for future in as_completed(futures, timeout=timeout_per + 10):
                try:
                    result = future.result(timeout=5)
                    round_results.append(result)

                    # Loop detection
                    if result['hash'] in seen_hashes:
                        warn(f"{result['personality']} produced identical output (LOOP)")
                        result['looped'] = True
                    else:
                        seen_hashes.add(result['hash'])

                    if result['answer']:
                        ok(f"{result['personality']}: {result['answer']}")
                    else:
                        warn(f"{result['personality']}: no answer")

                except FutureTimeoutError:
                    p = futures.get(future, "unknown")
                    warn(f"{p} timed out")
                    round_results.append({
                        "personality": p,
                        "answer": None,
                        "success": False,
                        "timeout": True
                    })
                except Exception as e:
                    warn(f"Future error: {e}")

        all_attempts.extend(round_results)
        full_log.append(f"\n[ROUND {round_num}]")
        for r in round_results:
            full_log.append(f"{r['personality']}: {r.get('answer', 'NONE')} ({r.get('response', '')[:100]}...)")

        # Save checkpoint
        save_checkpoint(pid, {"attempts": all_attempts, "rounds": round_num})

        # Vote
        answers = [r['answer'] for r in all_attempts if r.get('answer')]
        if not answers:
            warn(f"Round {round_num}: No answers yet")
            continue

        vote_counts = Counter(answers)
        consensus, count = vote_counts.most_common(1)[0]
        confidence = count / len(answers)

        log(f"Votes: {dict(vote_counts)}, Consensus: {consensus} ({confidence:.1%})")

        # Exit conditions
        if confidence >= 0.6 and count >= 3:
            ok(f"Strong consensus: {consensus}")
            final_answer = consensus
            break
        elif confidence >= 0.5 and round_num >= 2:
            ok(f"Weak consensus after {round_num} rounds: {consensus}")
            final_answer = consensus
            break
        elif time.time() - start_time > max_time * 0.8:
            warn(f"Time running out, accepting plurality: {consensus}")
            final_answer = consensus
            break
    else:
        # Exhausted rounds or time
        answers = [r['answer'] for r in all_attempts if r.get('answer')]
        if answers:
            final_answer = Counter(answers).most_common(1)[0][0]
            warn(f"Emergency exit: taking plurality {final_answer}")
        else:
            # Last resort: extract from any attempt
            fail("No valid answers, extracting from partial results")
            for attempt in reversed(all_attempts):
                resp = attempt.get('response', '')
                if resp and len(resp) > 20:
                    extracted = extract_answer(resp)
                    if extracted:
                        final_answer = extracted
                        warn(f"Extracted from failed attempt: {final_answer}")
                        break
            else:
                final_answer = None
                fail("Complete failure: no extractable answer")

    elapsed = time.time() - start_time
    full_log.append(f"\n[FINAL] {final_answer} after {elapsed:.1f}s, {len(all_attempts)} attempts")
    full_log.append(f"Finished: {datetime.now().isoformat()}")

    return "\n".join(full_log), final_answer

def load_problems():
    """Bulletproof problem loading."""
    try:
        with open(PROBLEMS_FILE) as f:
            content = f.read()
        matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", content, re.DOTALL)
        return [{"id": pid.strip(), "prompt": text.strip()} for pid, text in matches if pid.strip()]
    except Exception as e:
        fail(f"Problem loading failed: {e}")
        return []

def main():
    """Main runner with full crash immunity."""

    # Ensure directories exist
    for d in [OUTPUT_DIR, CHECKPOINT_DIR]:
        try:
            os.makedirs(d, exist_ok=True)
        except:
            pass

    problems = load_problems()
    if not problems:
        fail("No problems loaded, exiting")
        sys.exit(1)

    # Resume: skip completed
    try:
        completed = set(f[:-4] for f in os.listdir(OUTPUT_DIR)
                       if f.endswith(".txt") and not f.startswith("_") and not f.startswith("."))
    except:
        completed = set()

    pending = [p for p in problems if p["id"] not in completed]

    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  UNSTOPPABLE MODE: {len(pending)}/{len(problems)} problems{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  Crash-proof | Loop-proof | Always productive{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}\n")

    summary = []
    total_start = time.time()

    # 4 parallel problems max
    MAX_PARALLEL = 4

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
        futures = {executor.submit(unstoppable_solve, p["id"], p["prompt"]): p for p in pending}

        for future in as_completed(futures):
            p = futures[future]
            pid = p["id"]
            start = time.time()

            try:
                log_text, answer = future.result(timeout=700)
            except FutureTimeoutError:
                log_text = f"TIMEOUT after 700s"
                answer = None
                fail(f"{pid} timed out")
            except Exception as e:
                log_text = f"FATAL ERROR: {traceback.format_exc()}"
                answer = None
                fail(f"{pid} crashed: {e}")

            elapsed = time.time() - start

            # Save result
            try:
                filepath = os.path.join(OUTPUT_DIR, f"{pid}.txt")
                with open(filepath, "w") as f:
                    f.write(log_text)
            except Exception as e:
                warn(f"Save failed: {e}")
                filepath = "FAILED_TO_SAVE"

            summary.append({
                "id": pid,
                "answer": answer,
                "elapsed_seconds": round(elapsed, 1),
                "file": filepath
            })

            status = f"{C.GREEN}{answer}{C.RESET}" if answer else f"{C.RED}NONE{C.RESET}"
            print(f"\n{C.BOLD}[{len(summary)}/{len(pending)}] {pid}: {status} ({elapsed:.1f}s){C.RESET}\n")

    # Save summary
    try:
        with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
            json.dump(summary, f, indent=2)
    except Exception as e:
        warn(f"Summary save failed: {e}")

    total = time.time() - total_start

    print(f"\n{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}UNSTOPPABLE MODE COMPLETE{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{len(summary)}/{len(pending)} problems in {total/60:.1f} min{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}Success rate: {sum(1 for s in summary if s['answer'])}/{len(summary)}{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}\n")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        warn("\nInterrupted by user - progress saved in checkpoints")
        sys.exit(0)
    except Exception as e:
        fail(f"Catastrophic failure: {e}")
        fail(traceback.format_exc())
        sys.exit(1)
