#!/usr/bin/env python3
"""
ULTRA-FAST MODE: Skip all verification, accept first numeric answer, 5 parallel workers.
USE ONLY FOR SPEED TESTING OR PROBLEMS YOU TRUST THE MODEL ON.
"""
import requests, subprocess, re, json, time, os, sys
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"

SYSTEM_PROMPT = """Solve the math problem. Output format: FINAL ANSWER: [integer]
Use python/sympy code blocks only if you need computation. Otherwise just compute mentally and state the answer immediately."""

def load_problems():
    with open(PROBLEMS_FILE) as f:
        content = f.read()
    matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", content, re.DOTALL)
    return [{"id": pid.strip(), "prompt": text.strip()} for pid, text in matches]

def solve_fast(pid, prompt):
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
        "options": {"num_ctx": 32768, "temperature": 0.2, "num_predict": 2048}
    }
    try:
        r = requests.post(OLLAMA_URL, json=payload, timeout=300)
        text = r.json().get("response", "")
        # Extract any number that looks like an answer
        match = re.search(r"FINAL ANSWER:\s*(-?\d+)", text)
        if not match:
            match = re.search(r"(?:answer|result|sum)\s*(?:is|=|:)\s*(-?\d+)", text, re.IGNORECASE)
        return text, match.group(1) if match else None
    except Exception as e:
        return f"ERROR: {e}", None

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    problems = load_problems()

    completed = set(f[:-4] for f in os.listdir(OUTPUT_DIR) if f.endswith(".txt") and not f.startswith("_"))
    pending = [p for p in problems if p["id"] not in completed]

    print(f"{C.BOLD}FAST MODE: {len(pending)} problems, 5 parallel workers{C.RESET}\n")

    summary = []
    start_all = time.time()

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(solve_fast, p["id"], p["prompt"]): p for p in pending}

        for future in as_completed(futures):
            p = futures[future]
            pid = p["id"]
            start = time.time()
            log, answer = future.result()
            elapsed = time.time() - start

            filepath = os.path.join(OUTPUT_DIR, f"{pid}.txt")
            with open(filepath, "w") as f:
                f.write(f"=== {pid} ===\n{p['prompt']}\n\n{log}\n\nANSWER: {answer}")

            summary.append({"id": pid, "answer": answer, "elapsed_seconds": round(elapsed, 1), "file": filepath})
            status = f"{C.GREEN}{answer}{C.RESET}" if answer else f"{C.RED}NONE{C.RESET}"
            print(f"[{len(summary)}/{len(pending)}] {pid}: {status} ({elapsed:.1f}s)")

    with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
        json.dump(summary, f, indent=2)

    total = time.time() - start_all
    print(f"\n{C.BOLD}Done: {len(summary)} problems in {total/60:.1f} min ({total/len(summary):.1f}s avg){C.RESET}")

if __name__ == "__main__":
    main()
