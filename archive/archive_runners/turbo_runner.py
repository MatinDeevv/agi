#!/usr/bin/env python3
"""
TURBO MODE: Absolute maximum throughput.

Strategy:
- 12 parallel problems (test hardware limit)
- Single-shot attempts (no verification loops)
- Minimal prompts (tiny context = fast inference)
- No streaming overhead
- Race condition: first answer wins
- Batch API calls where possible
"""
import requests, re, json, time, os, sys
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from datetime import datetime

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"

def turbo_call(prompt):
    """Ultra-minimal model call."""
    payload = {
        "model": MODEL,
        "prompt": f"Solve. FINAL ANSWER: [integer]\n\n{prompt}",
        "stream": False,
        "options": {
            "num_ctx": 8192,        # tiny context
            "num_gpu": 35,
            "num_thread": 12,       # minimal threads
            "temperature": 0.4,
            "num_predict": 512,     # short output
            "top_k": 10,            # fast sampling
            "top_p": 0.85
        }
    }

    try:
        r = requests.post(OLLAMA_URL, json=payload, timeout=60)
        return r.json().get("response", "")
    except:
        return ""

def extract(text):
    """Fast extraction."""
    m = re.search(r"FINAL ANSWER:\s*(-?\d+)", text)
    if m: return m.group(1)
    m = re.search(r"(-?\d+)", text[-100:])
    return m.group(1) if m else None

def turbo_solve(pid, prompt):
    """Race 3 attempts, first answer wins."""
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(turbo_call, prompt) for _ in range(3)]

        # First to finish
        done, _ = wait(futures, timeout=90, return_when=FIRST_COMPLETED)

        # Cancel others
        for f in futures:
            if not f.done():
                f.cancel()

        # Get answer
        for f in done:
            try:
                text = f.result()
                answer = extract(text)
                if answer:
                    return answer
            except:
                pass

    return None

def load():
    try:
        with open(PROBLEMS_FILE) as f:
            m = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", f.read(), re.DOTALL)
        return [{"id": p.strip(), "prompt": t.strip()} for p, t in m]
    except:
        return []

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    problems = load()
    done = {f[:-4] for f in os.listdir(OUTPUT_DIR) if f.endswith(".txt") and not f.startswith("_")}
    pending = [p for p in problems if p["id"] not in done]

    print(f"\nTURBO: {len(pending)} problems, 12 parallel\n")

    summary = []
    start = time.time()

    with ThreadPoolExecutor(max_workers=12) as ex:
        futures = {ex.submit(turbo_solve, p["id"], p["prompt"]): p for p in pending}

        for f in as_completed(futures):
            p = futures[f]
            try:
                answer = f.result(timeout=5)
            except:
                answer = None

            # Save
            try:
                with open(os.path.join(OUTPUT_DIR, f"{p['id']}.txt"), "w") as file:
                    file.write(f"{p['id']}: {answer}")
            except:
                pass

            summary.append({"id": p["id"], "answer": answer, "elapsed_seconds": 0, "file": f"{p['id']}.txt"})
            print(f"[{len(summary)}/{len(pending)}] {p['id']}: {answer or 'NONE'}")

    # Save
    try:
        with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
            json.dump(summary, f, indent=2)
    except:
        pass

    elapsed = time.time() - start
    ok = sum(1 for s in summary if s["answer"])
    print(f"\nDONE: {ok}/{len(summary)} in {elapsed/60:.1f}m\n")

if __name__ == "__main__":
    main()
