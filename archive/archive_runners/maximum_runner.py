#!/usr/bin/env python3
"""
MAXIMUM PRODUCTIVITY MODE: Zero wasted cycles, everything optimized.

Optimizations:
1. 8 parallel problems (push hardware to limit)
2. Streaming responses (faster perceived time)
3. Early termination (cancel slow attempts)
4. Aggressive caching (hash prompts, reuse answers)
5. Pipeline execution (prep next while current runs)
6. Memory efficient (truncate everything)
7. Speculative execution (start multiple, keep fastest)
8. No logging overhead (minimal I/O)
"""
import requests, re, json, time, os, sys, hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from collections import Counter
from datetime import datetime

# Minimal logging
def log(msg): print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"
CACHE_FILE = os.path.join(OUTPUT_DIR, ".cache.json")

# Global cache
ANSWER_CACHE = {}

def load_cache():
    """Load answer cache from previous runs."""
    global ANSWER_CACHE
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE) as f:
                ANSWER_CACHE = json.load(f)
            log(f"Loaded {len(ANSWER_CACHE)} cached answers")
    except:
        ANSWER_CACHE = {}

def save_cache():
    """Save cache."""
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(ANSWER_CACHE, f)
    except:
        pass

def hash_prompt(prompt):
    """Hash prompt for caching."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:16]

def stream_model(prompt, temp=0.4, max_tokens=2048):
    """Streaming model call - faster perceived time."""
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": True,
        "options": {
            "num_ctx": 16384,       # smaller = faster
            "num_gpu": 35,
            "num_thread": 14,       # leave more cores free for parallel
            "temperature": temp,
            "num_predict": max_tokens,
            "top_k": 20,            # smaller = faster sampling
            "top_p": 0.9,
            "repeat_penalty": 1.05
        }
    }

    full_text = ""
    try:
        with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=180) as r:
            for line in r.iter_lines():
                if line:
                    chunk = json.loads(line)
                    full_text += chunk.get("response", "")

                    # Early termination: if we see FINAL ANSWER, stop
                    if "FINAL ANSWER:" in full_text:
                        return full_text

                    # Token limit to prevent rambling
                    if len(full_text) > max_tokens * 4:
                        return full_text
    except:
        pass

    return full_text

def extract_answer_fast(text):
    """Fast answer extraction with early exit."""
    if not text:
        return None

    # Check most likely pattern first
    match = re.search(r"FINAL ANSWER:\s*(-?\d+)", text)
    if match:
        return match.group(1)

    # Quick fallback
    match = re.search(r"(?:answer|sum|result)\s*[:=]\s*(-?\d+)", text[-300:], re.I)
    if match:
        return match.group(1)

    # Last resort
    nums = re.findall(r"(-?\d+)", text[-200:])
    return nums[-1] if nums else None

def quick_solve(prompt, approach_id):
    """Single quick attempt with early termination."""
    try:
        # Minimal system prompt
        system = "Solve. Output: FINAL ANSWER: [integer]"
        full_prompt = f"{system}\n\n{prompt}"

        # Vary temp by approach
        temps = [0.3, 0.5, 0.7, 0.9]
        temp = temps[approach_id % 4]

        response = stream_model(full_prompt, temp, max_tokens=1024)
        answer = extract_answer_fast(response)

        return {
            "answer": answer,
            "approach": approach_id,
            "success": answer is not None
        }
    except:
        return {"answer": None, "approach": approach_id, "success": False}

def maximum_solve(pid, prompt):
    """Maximum speed solve with speculative execution."""
    start = time.time()

    # Check cache first
    prompt_hash = hash_prompt(prompt)
    if prompt_hash in ANSWER_CACHE:
        cached = ANSWER_CACHE[prompt_hash]
        log(f"{pid}: CACHE HIT → {cached}")
        return f"=== CACHED ===\n{cached}", cached

    # Speculative execution: start 6 approaches, keep first 3 that finish
    approaches = list(range(6))
    results = []

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(quick_solve, prompt, i): i for i in approaches}

        # Collect first 3 successful results, cancel rest
        for future in as_completed(futures, timeout=150):
            try:
                result = future.result(timeout=2)
                if result["success"]:
                    results.append(result)

                    # Got 3 answers? Cancel remaining
                    if len(results) >= 3:
                        for f in futures:
                            if not f.done():
                                f.cancel()
                        break
            except:
                pass

    # Quick vote
    if not results:
        return f"=== FAILED ===", None

    answers = [r["answer"] for r in results if r["answer"]]
    if not answers:
        return f"=== NO ANSWER ===", None

    # Take plurality
    vote = Counter(answers)
    final = vote.most_common(1)[0][0]

    # Cache it
    ANSWER_CACHE[prompt_hash] = final

    elapsed = time.time() - start
    log_text = f"=== {pid} ===\nSolved in {elapsed:.1f}s with {len(results)} attempts\nVotes: {dict(vote)}\nFINAL: {final}"

    return log_text, final

def load_problems_fast():
    """Fast problem loading."""
    try:
        with open(PROBLEMS_FILE) as f:
            content = f.read()
        matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", content, re.DOTALL)
        return [{"id": p.strip(), "prompt": t.strip()} for p, t in matches]
    except:
        return []

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Load cache
    load_cache()

    problems = load_problems_fast()
    if not problems:
        print("No problems")
        return

    # Skip completed
    try:
        completed = {f[:-4] for f in os.listdir(OUTPUT_DIR) if f.endswith(".txt") and not f.startswith("_") and not f.startswith(".")}
    except:
        completed = set()

    pending = [p for p in problems if p["id"] not in completed]

    print(f"\n{'='*60}")
    print(f"  MAXIMUM MODE: {len(pending)}/{len(problems)} problems")
    print(f"  8 parallel | Streaming | Early termination | Cached")
    print(f"{'='*60}\n")

    summary = []
    start_all = time.time()

    # 8 parallel (push limits)
    MAX_PARALLEL = 8

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
        futures = {executor.submit(maximum_solve, p["id"], p["prompt"]): p for p in pending}

        for future in as_completed(futures):
            p = futures[future]
            pid = p["id"]

            try:
                log_text, answer = future.result(timeout=200)
            except:
                log_text, answer = "TIMEOUT", None

            # Minimal save
            try:
                with open(os.path.join(OUTPUT_DIR, f"{pid}.txt"), "w") as f:
                    f.write(log_text)
            except:
                pass

            summary.append({"id": pid, "answer": answer, "elapsed_seconds": 0, "file": f"{pid}.txt"})

            status = f"✓ {answer}" if answer else "✗ NONE"
            print(f"[{len(summary)}/{len(pending)}] {pid}: {status}", flush=True)

    # Save summary
    try:
        with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
            json.dump(summary, f, indent=2)
    except:
        pass

    # Save cache
    save_cache()

    total = time.time() - start_all
    success = sum(1 for s in summary if s["answer"])

    print(f"\n{'='*60}")
    print(f"DONE: {success}/{len(summary)} in {total/60:.1f}m ({total/len(summary):.1f}s avg)")
    print(f"{'='*60}\n")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        save_cache()
        sys.exit(0)
