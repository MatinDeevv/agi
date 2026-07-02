#!/usr/bin/env python3
"""
GOD MODE: Maximum hardware utilization + imposter syndrome + ADHD traits.

Hardware: 20 CPU threads, 32GB RAM, RTX 3050 4GB
Strategy:
- 4 parallel problems (max before OOM)
- Each problem gets multi-personality treatment:
  * Imposter (doubts everything, rechecks obsessively)
  * ADHD (hyperfocus bursts, pattern recognition, lateral thinking)
  * Savant (pure computation, no prose)
  * Skeptic (adversarial verification)
- Context switching between approaches when stuck
- Self-doubt triggers re-derivation from scratch
"""
import requests, subprocess, re, json, time, os, sys, random
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter

class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    MAGENTA = "\033[95m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

def log(msg): print(f"{C.CYAN}[LOG]{C.RESET} {msg}")
def warn(msg): print(f"{C.YELLOW}[WARN]{C.RESET} {msg}")
def ok(msg): print(f"{C.GREEN}[OK]{C.RESET} {msg}")
def fail(msg): print(f"{C.RED}[FAIL]{C.RESET} {msg}")
def thought(msg): print(f"{C.MAGENTA}[THOUGHT]{C.RESET} {msg}")

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"

PERSONALITIES = {
    "imposter": """You are a brilliant mathematician with severe imposter syndrome.

TRAITS:
- Constantly second-guess your work
- Re-derive from scratch when uncertain (which is often)
- Compulsively verify with multiple methods
- Assume you made a mistake until proven otherwise
- Use code blocks obsessively for verification

When you get an answer, DOUBT IT. Check it three different ways before accepting.
End with: FINAL ANSWER: [integer] (only after triple-checking)""",

    "adhd": """You are a mathematician with ADHD - hyperfocus mode activated.

TRAITS:
- See patterns others miss
- Jump between approaches rapidly when stuck
- Hyperfocus on the core insight, ignore ceremony
- Think laterally - try the weird approach first
- Get impatient with slow methods, find shortcuts
- Random tangents sometimes lead to breakthroughs

Use bursts of intense focus. Switch approaches every 100 tokens if stuck.
End with: FINAL ANSWER: [integer]""",

    "savant": """You are a computational savant. No internal monologue, pure execution.

TRAITS:
- Immediate pattern recognition
- Write code first, explain never
- No prose, just computation
- Symbolic manipulation at thought-speed
- Trust your instincts completely

Output: code blocks → numerical answer. No explanation.
End with: FINAL ANSWER: [integer]""",

    "skeptic": """You are a paranoid skeptic reviewing someone else's work.

TRAITS:
- Assume every answer is wrong until proven otherwise
- Test edge cases aggressively
- Look for off-by-one errors, sign errors, formula mistakes
- Demand independent verification
- Only accept ironclad proof

Your job: BREAK the proposed answer or confirm it survives attack.
End with: FINAL ANSWER: [integer]"""
}

def load_problems():
    with open(PROBLEMS_FILE) as f:
        content = f.read()
    matches = re.findall(r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END", content, re.DOTALL)
    return [{"id": pid.strip(), "prompt": text.strip()} for pid, text in matches]

def call_model(prompt, system_prompt, temp=0.5, max_tokens=8192):
    """Optimized for RTX 3050: smaller context, GPU layers maxed."""
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "system": system_prompt,
        "stream": False,
        "options": {
            "num_ctx": 32768,      # smaller = faster on hybrid CPU+GPU
            "num_gpu": 35,         # push more to GPU (was 20, try 35)
            "num_thread": 16,      # leave 4 cores for system
            "temperature": temp,
            "num_predict": max_tokens,
            "top_k": 40,
            "top_p": 0.92,
            "repeat_penalty": 1.05
        }
    }
    try:
        r = requests.post(OLLAMA_URL, json=payload, timeout=900)
        return r.json().get("response", "")
    except Exception as e:
        return f"ERROR: {e}"

def extract_answer(text):
    match = re.search(r"FINAL ANSWER:\s*(-?\d+)", text)
    if match:
        return match.group(1)
    match = re.search(r"(?:answer|result|sum)\s*(?:is|=|:)\s*(-?\d+)", text, re.IGNORECASE)
    return match.group(1) if match else None

def god_mode_solve(pid, prompt):
    """Multi-personality attack with context switching."""
    log(f"\n{'='*70}")
    log(f"GOD MODE: {pid}")
    log(f"{'='*70}")

    full_log = [
        f"=== {pid} ===",
        f"Started: {datetime.now().isoformat()}",
        f"\nPROMPT:\n{prompt}\n",
        "-"*70
    ]

    # ROUND 1: Parallel personality attacks
    log(f"[ROUND 1] Deploying 4 personalities in parallel...")

    personalities_used = ["imposter", "adhd", "savant", "skeptic"]
    results = {}

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {}
        for p in personalities_used:
            temp = random.uniform(0.3, 0.7) if p == "adhd" else 0.4
            future = executor.submit(call_model, prompt, PERSONALITIES[p], temp)
            futures[future] = p

        for future in as_completed(futures):
            p = futures[future]
            response = future.result()
            answer = extract_answer(response)
            results[p] = {"response": response, "answer": answer}

            full_log.append(f"\n[{p.upper()} PERSONALITY]\n{response}\nAnswer: {answer}")

            if answer:
                ok(f"{p}: {answer}")
            else:
                warn(f"{p}: no answer")

    # Vote
    answers = [r["answer"] for r in results.values() if r["answer"]]
    if not answers:
        fail("All personalities failed to produce answer")
        full_log.append("\n[FAIL] No answers extracted")
        return "\n".join(full_log), None

    vote_counts = Counter(answers)
    consensus, count = vote_counts.most_common(1)[0]

    log(f"\n[ROUND 1 VOTES] {dict(vote_counts)}")
    log(f"Consensus: {consensus} ({count}/{len(answers)} votes)")
    full_log.append(f"\n[VOTES] {dict(vote_counts)}")

    # ROUND 2: If not unanimous, trigger imposter syndrome cascade
    if count < len(answers):
        warn("Non-unanimous → triggering IMPOSTER SYNDROME cascade")
        thought("What if they're all wrong? Let me re-derive from scratch...")

        # Imposter re-derives with self-doubt
        imposter_prompt = f"""{prompt}

PREVIOUS ATTEMPTS GOT: {dict(vote_counts)}

You don't trust any of them. Something feels off. Re-derive from FIRST PRINCIPLES.
Check for:
- Misread problem statement
- Off-by-one errors
- Sign mistakes
- Wrong formula
- Edge cases

FINAL ANSWER: [integer]"""

        imposter_response = call_model(imposter_prompt, PERSONALITIES["imposter"], temp=0.3)
        imposter_answer = extract_answer(imposter_response)
        full_log.append(f"\n[IMPOSTER SYNDROME RE-DERIVATION]\n{imposter_response}\nAnswer: {imposter_answer}")

        if imposter_answer:
            ok(f"Imposter re-derivation: {imposter_answer}")
            answers.append(imposter_answer)
            vote_counts = Counter(answers)
            consensus, count = vote_counts.most_common(1)[0]
            log(f"Updated votes: {dict(vote_counts)}")
        else:
            warn("Imposter re-derivation also failed")

    # ROUND 3: ADHD hyperfocus if still uncertain
    if count < len(answers) * 0.6:
        warn("Still uncertain → triggering ADHD HYPERFOCUS")
        thought("Wait, what if we approach this COMPLETELY differently?")

        # ADHD tries weird angle
        adhd_prompt = f"""{prompt}

PREVIOUS APPROACHES: {dict(vote_counts)}
They're stuck in conventional thinking.

Try the WEIRD approach:
- Symmetry argument
- Generating functions
- Combinatorial identity
- Graph theory angle
- Probabilistic method
- Something nobody else would try

FINAL ANSWER: [integer]"""

        adhd_response = call_model(adhd_prompt, PERSONALITIES["adhd"], temp=0.8)
        adhd_answer = extract_answer(adhd_response)
        full_log.append(f"\n[ADHD HYPERFOCUS LATERAL]\n{adhd_response}\nAnswer: {adhd_answer}")

        if adhd_answer:
            ok(f"ADHD lateral thinking: {adhd_answer}")
            answers.append(adhd_answer)
            vote_counts = Counter(answers)
            consensus, count = vote_counts.most_common(1)[0]
            log(f"Updated votes: {dict(vote_counts)}")

    # FINAL: Skeptic verification
    log(f"\n[FINAL] Skeptic verification of {consensus}")

    skeptic_prompt = f"""{prompt}

PROPOSED ANSWER: {consensus}
VOTE COUNT: {vote_counts[consensus]}/{len(answers)}

Your job: ATTACK this answer. Find the flaw or confirm it's bulletproof.

FINAL ANSWER: [integer]"""

    skeptic_response = call_model(skeptic_prompt, PERSONALITIES["skeptic"], temp=0.25)
    skeptic_answer = extract_answer(skeptic_response)
    full_log.append(f"\n[SKEPTIC VERIFICATION]\n{skeptic_response}\nAnswer: {skeptic_answer}")

    if skeptic_answer == consensus:
        ok(f"Skeptic CONFIRMS: {consensus}")
        final_answer = consensus
    elif skeptic_answer:
        warn(f"Skeptic REJECTS {consensus}, proposes {skeptic_answer}")
        # Final vote
        answers.append(skeptic_answer)
        final_counter = Counter(answers)
        final_answer = final_counter.most_common(1)[0][0]
        log(f"Final vote: {dict(final_counter)}")
        log(f"FINAL ANSWER: {final_answer}")
    else:
        warn("Skeptic unclear, going with consensus")
        final_answer = consensus

    full_log.append(f"\n[FINAL ANSWER] {final_answer}")
    full_log.append(f"Finished: {datetime.now().isoformat()}")

    return "\n".join(full_log), final_answer

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    problems = load_problems()

    completed = set(f[:-4] for f in os.listdir(OUTPUT_DIR) if f.endswith(".txt") and not f.startswith("_"))
    pending = [p for p in problems if p["id"] not in completed]

    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  GOD MODE: {len(pending)} problems{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  Multi-personality + Imposter Syndrome + ADHD{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  Hardware: 20 CPUs, 32GB RAM, RTX 3050 4GB{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}  Parallel: 4 problems max{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}\n")

    summary = []
    total_start = time.time()

    # 4 parallel problems (max before OOM on 4GB GPU)
    MAX_PARALLEL = 4

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
        futures = {executor.submit(god_mode_solve, p["id"], p["prompt"]): p for p in pending}

        for future in as_completed(futures):
            p = futures[future]
            pid = p["id"]
            start = time.time()

            try:
                log_text, answer = future.result()
            except Exception as e:
                log_text = f"FATAL ERROR: {e}"
                answer = None
                fail(f"Fatal error on {pid}: {e}")

            elapsed = time.time() - start
            filepath = os.path.join(OUTPUT_DIR, f"{pid}.txt")
            with open(filepath, "w") as f:
                f.write(log_text)

            summary.append({"id": pid, "answer": answer, "elapsed_seconds": round(elapsed, 1), "file": filepath})
            status = f"{C.GREEN}{answer}{C.RESET}" if answer else f"{C.RED}NONE{C.RESET}"
            print(f"\n{C.BOLD}[{len(summary)}/{len(pending)}] {pid}: {status} ({elapsed:.1f}s){C.RESET}\n")

    with open(os.path.join(OUTPUT_DIR, "_SUMMARY.json"), "w") as f:
        json.dump(summary, f, indent=2)

    total = time.time() - total_start
    print(f"\n{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}GOD MODE COMPLETE{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{len(summary)} problems in {total/60:.1f} min{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}Avg: {total/len(summary):.1f}s per problem{C.RESET}")
    print(f"{C.BOLD}{C.MAGENTA}{'='*70}{C.RESET}\n")

if __name__ == "__main__":
    main()
