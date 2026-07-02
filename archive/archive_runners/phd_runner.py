#!/usr/bin/env python3
"""
PHD MODE: Multi-attempt, adversarial verification, cross-checking, maximum rigor.
Attacks every problem like a doctoral thesis defense.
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

def log(msg): print(f"{C.CYAN}{msg}{C.RESET}")
def warn(msg): print(f"{C.YELLOW}[WARN]{C.RESET} {msg}")
def ok(msg): print(f"{C.GREEN}[OK]{C.RESET} {msg}")
def fail(msg): print(f"{C.RED}[FAIL]{C.RESET} {msg}")

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"

SYSTEM_PROMPTS = {
    "constructive": """You are a rigorous mathematician solving a research-level problem.

APPROACH: Constructive proof. Build the solution step-by-step from first principles.
Use code blocks for computation. Verify each intermediate result.
End with: FINAL ANSWER: [integer]""",

    "adversarial": """You are a skeptical reviewer checking someone else's answer.

APPROACH: Try to DISPROVE the proposed answer by finding counterexamples or edge cases.
Only accept it if you cannot break it after thorough checking.
End with: FINAL ANSWER: [integer] (only if it survives your attack)""",

    "computational": """You are a computational mathematician.

APPROACH: Brute force or algorithmic. Write optimized code to compute the answer.
Verify with independent method. No hand-waving.
End with: FINAL ANSWER: [integer]""",

    "algebraic": """You are a pure mathematician.

APPROACH: Symbolic manipulation. Use symmetry, generating functions, or closed-form solutions.
Verify numerically at the end.
End with: FINAL ANSWER: [integer]"""
}

def load_problems():
    with open(PROBLEMS_FILE) as f:
        content = f.read()
    matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", content, re.DOTALL)
    return [{"id": pid.strip(), "prompt": text.strip()} for pid, text in matches]

def call_model(prompt, system_prompt, temp=0.4, max_tokens=16384):
    """Single model call with timeout."""
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "system": system_prompt,
        "stream": False,
        "options": {
            "num_ctx": 131072,
            "temperature": temp,
            "num_predict": max_tokens,
            "top_k": 40,
            "top_p": 0.95
        }
    }
    try:
        r = requests.post(OLLAMA_URL, json=payload, timeout=600)
        return r.json().get("response", "")
    except Exception as e:
        return f"ERROR: {e}"

def extract_answer(text):
    """Extract answer from model output."""
    match = re.search(r"FINAL ANSWER:\s*(-?\d+)", text)
    if match:
        return match.group(1)
    # Fallback
    match = re.search(r"(?:answer|result|sum)\s*(?:is|=|:)\s*(-?\d+)", text, re.IGNORECASE)
    return match.group(1) if match else None

def solve_phd(pid, prompt):
    """PhD-level multi-approach solving."""
    log(f"\n{'='*60}")
    log(f"PHD MODE: {pid}")
    log(f"{'='*60}")

    full_log = [f"=== {pid} ===", f"Started: {datetime.now().isoformat()}", f"\nPROMPT:\n{prompt}\n", "-"*60]

    # PHASE 1: Multiple independent attempts with different approaches
    attempts = {}
    approaches = ["constructive", "computational", "algebraic"]

    log(f"[PHASE 1] Running {len(approaches)} independent approaches...")
    for approach in approaches:
        log(f"  - {approach} approach...")
        response = call_model(prompt, SYSTEM_PROMPTS[approach], temp=0.4)
        answer = extract_answer(response)
        attempts[approach] = {"response": response, "answer": answer}
        full_log.append(f"\n[ATTEMPT: {approach.upper()}]\n{response}\nExtracted answer: {answer}")
        if answer:
            ok(f"{approach}: {answer}")
        else:
            warn(f"{approach}: no answer extracted")

    # Count votes
    answers = [a["answer"] for a in attempts.values() if a["answer"]]
    if not answers:
        fail("No answers from any approach")
        full_log.append("\n[RESULT] FAILED: No answers extracted from any approach")
        return "\n".join(full_log), None

    # Find consensus
    from collections import Counter
    vote_counts = Counter(answers)
    consensus_answer, consensus_count = vote_counts.most_common(1)[0]

    log(f"\n[PHASE 1 RESULTS]")
    log(f"  Votes: {dict(vote_counts)}")
    log(f"  Consensus: {consensus_answer} ({consensus_count}/{len(answers)} votes)")
    full_log.append(f"\n[VOTES] {dict(vote_counts)}")
    full_log.append(f"[CONSENSUS] {consensus_answer} ({consensus_count}/{len(answers)} votes)")

    # PHASE 2: Adversarial verification if not unanimous
    if consensus_count < len(answers):
        log(f"\n[PHASE 2] Non-unanimous vote — running adversarial verification...")
        adversarial_prompt = f"""{prompt}

PROPOSED ANSWER: {consensus_answer}

Your job: Try to DISPROVE this answer. Check for:
- Computational errors
- Missed edge cases
- Wrong interpretation of problem
- Off-by-one errors

If you find a flaw, propose the CORRECT answer.
If the answer survives your attack, confirm it.

FINAL ANSWER: [integer]"""

        adv_response = call_model(adversarial_prompt, SYSTEM_PROMPTS["adversarial"], temp=0.3)
        adv_answer = extract_answer(adv_response)
        full_log.append(f"\n[ADVERSARIAL VERIFICATION]\n{adv_response}\nVerified answer: {adv_answer}")

        if adv_answer and adv_answer != consensus_answer:
            warn(f"Adversarial check found different answer: {adv_answer}")
            log(f"  Re-running with higher temperature to break tie...")

            # Tie-breaker with higher creativity
            tiebreak_response = call_model(prompt, SYSTEM_PROMPTS["constructive"], temp=0.8)
            tiebreak_answer = extract_answer(tiebreak_response)
            full_log.append(f"\n[TIE-BREAKER]\n{tiebreak_response}\nAnswer: {tiebreak_answer}")

            # Final vote
            final_votes = [consensus_answer] * consensus_count + [adv_answer, tiebreak_answer]
            final_counter = Counter(final_votes)
            final_answer = final_counter.most_common(1)[0][0]
            log(f"  Final votes: {dict(final_counter)}")
            log(f"  FINAL ANSWER: {final_answer}")
            full_log.append(f"\n[FINAL VOTE] {dict(final_counter)}")
        else:
            ok(f"Adversarial verification confirms: {consensus_answer}")
            final_answer = consensus_answer
    else:
        ok(f"Unanimous vote: {consensus_answer}")
        final_answer = consensus_answer

    # PHASE 3: Numerical verification (if time permits)
    log(f"\n[PHASE 3] Numerical spot-check...")
    verify_prompt = f"""{prompt}

Verify that {final_answer} is correct by checking it against the original problem constraints.
Use a ```python``` or ```verify``` code block to check numerically.

Confirm: FINAL ANSWER: {final_answer}"""

    verify_response = call_model(verify_prompt, SYSTEM_PROMPTS["computational"], temp=0.2)
    full_log.append(f"\n[NUMERICAL VERIFICATION]\n{verify_response}")

    verify_answer = extract_answer(verify_response)
    if verify_answer and verify_answer == final_answer:
        ok(f"Numerical verification PASSED: {final_answer}")
    else:
        warn(f"Numerical verification unclear or disagreed")

    full_log.append(f"\n[FINAL ANSWER] {final_answer}")
    full_log.append(f"Finished: {datetime.now().isoformat()}")

    return "\n".join(full_log), final_answer

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    problems = load_problems()

    completed = set(f[:-4] for f in os.listdir(OUTPUT_DIR) if f.endswith(".txt") and not f.startswith("_"))
    pending = [p for p in problems if p["id"] not in completed]

    print(f"{C.BOLD}{'='*60}{C.RESET}")
    print(f"{C.BOLD}  PHD MODE: {len(pending)} problems{C.RESET}")
    print(f"{C.BOLD}  Multi-attempt + adversarial verification{C.RESET}")
    print(f"{C.BOLD}{'='*60}{C.RESET}\n")

    summary = []
    total_start = time.time()

    # Run 2 problems in parallel (PhD mode is heavy)
    MAX_PARALLEL = 2

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
        futures = {executor.submit(solve_phd, p["id"], p["prompt"]): p for p in pending}

        for future in as_completed(futures):
            p = futures[future]
            pid = p["id"]
            start = time.time()

            try:
                log, answer = future.result()
            except Exception as e:
                log = f"FATAL ERROR: {e}"
                answer = None
                fail(f"Fatal error on {pid}: {e}")

            elapsed = time.time() - start
            filepath = os.path.join(OUTPUT_DIR, f"{pid}.txt")
            with open(filepath, "w") as f:
                f.write(log)

            summary.append({"id": pid, "answer": answer, "elapsed_seconds": round(elapsed, 1), "file": filepath})
            status = f"{C.GREEN}{answer}{C.RESET}" if answer else f"{C.RED}NONE{C.RESET}"
            print(f"\n{C.BOLD}[{len(summary)}/{len(pending)}] {pid}: {status} ({elapsed:.1f}s){C.RESET}\n")

    with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
        json.dump(summary, f, indent=2)

    total = time.time() - total_start
    print(f"\n{C.BOLD}{'='*60}{C.RESET}")
    print(f"{C.BOLD}PHD MODE COMPLETE{C.RESET}")
    print(f"{C.BOLD}{len(summary)} problems in {total/60:.1f} min{C.RESET}")
    print(f"{C.BOLD}Avg: {total/len(summary):.1f}s per problem{C.RESET}")
    print(f"{C.BOLD}{'='*60}{C.RESET}\n")

if __name__ == "__main__":
    main()
