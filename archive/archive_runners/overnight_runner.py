"""
Overnight Problem Runner for Qwythos — v2
===========================================
- Pre-flight checks every dependency BEFORE running anything, with clear
  pass/fail output. If anything's broken, it tells you exactly what and
  stops — it will never silently run all night against a broken setup.
- TRUE live streaming: you watch tokens appear in real time, exactly like
  watching `ollama run` directly, including a visual marker for where
  thinking ends and the answer begins (based on the `</think>` tag your
  model actually emits).
- Fresh context (new session) for every problem — zero memory bleed.
- Real tool execution mid-generation: python, sympy, bash, verify.
- Each problem's full transcript saved to its own file as it goes — even
  if you kill the script mid-run, completed problems are already saved.
- Ctrl+C is handled gracefully: saves partial progress, doesn't crash ugly.

Run with: python overnight_runner.py
Run preflight checks only (no problems run): python overnight_runner.py --check-only
"""

import requests
import subprocess
import re
import json
import time
import os
import sys
import signal
import threading
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# TERMINAL COLORS (ANSI — works in modern PowerShell / Windows Terminal)
# ============================================================

class C:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

def ok(msg):    print(f"{C.GREEN}  [OK]{C.RESET} {msg}")
def fail(msg):  print(f"{C.RED}  [FAIL]{C.RESET} {msg}")
def warn(msg):  print(f"{C.YELLOW}  [WARN]{C.RESET} {msg}")
def info(msg):  print(f"{C.CYAN}{msg}{C.RESET}")

# ============================================================
# CONFIG
# ============================================================

OLLAMA_BASE = "http://localhost:11434"
OLLAMA_GENERATE_URL = f"{OLLAMA_BASE}/api/generate"
OLLAMA_TAGS_URL = f"{OLLAMA_BASE}/api/tags"
MODEL_NAME = "qwythos"
OUTPUT_DIR = "problem_results"
PROBLEMS_FILE = "problems.txt"
CONTEXT_SIZE = 65536   # smaller context = faster inference

PYTHON_CMD = None  # auto-detected at preflight — DO NOT hardcode python3/python

SYSTEM_PROMPT = """You are a rigorous problem solver with real code execution tools.

# RULES

1. THINK briefly: identify the mathematical structure and method (1-3 sentences max).
2. COMPUTE via tool: write a ```python```, ```sympy```, or ```verify``` code block. Never hand-compute what a tool can do.
3. VERIFY: before finalizing, run a ```verify``` block that checks your answer against the ORIGINAL problem conditions independently.
4. ANSWER: end with exactly `FINAL ANSWER: [integer]` once verified.

# CRITICAL CONSTRAINTS

- After any code block, STOP and wait for output. Do not guess the result.
- Never run the same code twice. If output is wrong, try a DIFFERENT approach.
- If your code errors, fix the bug — do not re-run identical code.
- If the problem asks for m+n+p or similar, compute that sum yourself and report the single integer.
- Keep thinking SHORT. Spend tokens on code, not prose.
- You have tools: python (general computation), sympy (symbolic algebra), verify (independent check), bash (system).

# OUTPUT FORMAT

Once verified, end your response with exactly:
FINAL ANSWER: [integer]
"""

# ============================================================
# PROBLEM LOADING
# ============================================================

def load_problems_from_file(filepath):
    """
    Loads problems using explicit ### PROBLEM_ID: <id> ... ### END delimiters.
    See PROBLEM_FORMAT_SPEC.md for the full spec. Falls back to blank-line
    splitting if no tags are found at all.
    """
    if not os.path.exists(filepath):
        return None

    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    if not content.strip():
        return None

    pattern = r"###\s*PROBLEM_ID:\s*(\S+)\s*\n(.*?)\n###\s*END"
    matches = re.findall(pattern, content, re.DOTALL)

    if not matches:
        raw_problems = [p.strip() for p in re.split(r"\n\s*\n", content.strip()) if p.strip()]
        if not raw_problems:
            return None
        return [{"id": f"problem_{i+1:02d}", "prompt": text} for i, text in enumerate(raw_problems)]

    problems = []
    for i, (pid, text) in enumerate(matches):
        clean_id = pid.strip() if pid.strip() else f"problem_{i+1:02d}"
        problems.append({"id": clean_id, "prompt": text.strip()})
    return problems


PROBLEMS_FALLBACK = [
    {"id": "ordered_pairs_no_zero",
     "prompt": "Find the number of ordered pairs of positive integers (a,b) such that a+b=1000 and neither a nor b has a zero digit."},
    {"id": "prime_quartic",
     "prompt": "Let p be the least prime number for which there exists a positive integer n such that n^4+1 is divisible by p^2. Find the least positive integer m such that m^4+1 is divisible by p^2."},
]

# ============================================================
# TOOL EXECUTION (uses auto-detected PYTHON_CMD, not hardcoded)
# ============================================================

def extract_code_block(text):
    patterns = {
        "python": r"```python\s*\n(.*?)\n```",
        "sympy":  r"```sympy\s*\n(.*?)\n```",
        "bash":   r"```bash\s*\n(.*?)\n```",
        "verify": r"```verify\s*\n(.*?)\n```",
    }
    earliest, earliest_pos = None, len(text) + 1
    for tool_type, pattern in patterns.items():
        match = re.search(pattern, text, re.DOTALL)
        if match and match.start() < earliest_pos:
            earliest, earliest_pos = (tool_type, match.group(1)), match.start()
    return earliest if earliest else (None, None)


def execute_python(code, timeout=30):
    try:
        result = subprocess.run([PYTHON_CMD, "-c", code], capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            return f"[ERROR]\n{result.stderr.strip()}"
        return result.stdout.strip() if result.stdout.strip() else "[no output printed — use print() to see results]"
    except subprocess.TimeoutExpired:
        return "[ERROR] code execution timed out (30s limit)"
    except Exception as e:
        return f"[ERROR] {str(e)}"


def execute_sympy(code, timeout=30):
    return execute_python("from sympy import *\n" + code, timeout=timeout)


def execute_bash(code, timeout=15):
    try:
        result = subprocess.run(code, shell=True, capture_output=True, text=True, timeout=timeout)
        output = result.stdout.strip()
        if result.stderr.strip():
            output += f"\n[stderr]\n{result.stderr.strip()}"
        return output if output else "[no output]"
    except subprocess.TimeoutExpired:
        return "[ERROR] bash command timed out (15s limit)"
    except Exception as e:
        return f"[ERROR] {str(e)}"


def execute_verify(code, timeout=30):
    return execute_python(code, timeout=timeout)


TOOL_DISPATCH = {"python": execute_python, "sympy": execute_sympy, "bash": execute_bash, "verify": execute_verify}

# ============================================================
# PRE-FLIGHT CHECKS — runs every time, before anything else
# ============================================================

def detect_python_cmd():
    """Windows usually only has 'python', not 'python3'. Detect the real one."""
    for candidate in ["python3", "python"]:
        try:
            result = subprocess.run([candidate, "--version"], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                return candidate
        except FileNotFoundError:
            continue
        except Exception:
            continue
    return None


def check_python():
    global PYTHON_CMD
    PYTHON_CMD = detect_python_cmd()
    if PYTHON_CMD:
        ok(f"Python found and working (using command: '{PYTHON_CMD}')")
        return True
    fail("No working Python interpreter found (tried 'python3' and 'python'). Tool execution will not work.")
    return False


def check_sympy():
    if not PYTHON_CMD:
        fail("Skipped sympy check — no Python interpreter available")
        return False
    try:
        result = subprocess.run([PYTHON_CMD, "-c", "import sympy; print(sympy.__version__)"],
                                 capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            ok(f"sympy installed (version {result.stdout.strip()})")
            return True
        fail(f"sympy not installed — run: {PYTHON_CMD} -m pip install sympy")
        return False
    except Exception as e:
        fail(f"Could not check sympy: {e}")
        return False


def check_ollama_running():
    try:
        r = requests.get(OLLAMA_TAGS_URL, timeout=5)
        r.raise_for_status()
        ok("Ollama server is reachable")
        return True, r.json()
    except requests.exceptions.ConnectionError:
        fail("Ollama is not running or not reachable on localhost:11434 — run 'ollama serve' in another terminal first")
        return False, None
    except Exception as e:
        fail(f"Could not reach Ollama: {e}")
        return False, None


def check_model_exists(tags_data):
    if tags_data is None:
        fail("Skipped model check — Ollama wasn't reachable")
        return False
    model_names = [m.get("name", "") for m in tags_data.get("models", [])]
    # Exact match first (e.g. "qwythos:latest"), then fall back to exact base name only
    exact_matches = [m for m in model_names if m == MODEL_NAME or m == f"{MODEL_NAME}:latest"]
    if exact_matches:
        ok(f"Model '{MODEL_NAME}' found (matched exactly: {exact_matches[0]})")
        return True
    fail(f"Model '{MODEL_NAME}' (exact) not found. Available models: {model_names if model_names else '(none)'}")
    fail(f"  -> If you meant a variant like 'qwythos-test', set MODEL_NAME at the top of this script to that exact name.")
    return False


def check_problems_file():
    problems = load_problems_from_file(PROBLEMS_FILE)
    if problems is None:
        warn(f"'{PROBLEMS_FILE}' not found or empty — will use {len(PROBLEMS_FALLBACK)} built-in fallback problems")
        return True, PROBLEMS_FALLBACK
    ok(f"'{PROBLEMS_FILE}' parsed successfully — {len(problems)} problem(s) found: {', '.join(p['id'] for p in problems)}")
    return True, problems


def check_output_dir():
    try:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        test_path = os.path.join(OUTPUT_DIR, ".write_test")
        with open(test_path, "w") as f:
            f.write("test")
        os.remove(test_path)
        ok(f"Output directory '{OUTPUT_DIR}/' is writable")
        return True
    except Exception as e:
        fail(f"Cannot write to output directory '{OUTPUT_DIR}/': {e}")
        return False


def check_live_roundtrip():
    """The most important check: actually talk to the model end to end."""
    info("  Running a live test prompt against the model (this may take 10-30s to load)...")
    try:
        payload = {
            "model": MODEL_NAME,
            "prompt": "Respond with exactly: FINAL ANSWER: 4",
            "system": SYSTEM_PROMPT,
            "stream": False,
            "options": {"num_ctx": CONTEXT_SIZE}
        }
        start = time.time()
        r = requests.post(OLLAMA_GENERATE_URL, json=payload)
        r.raise_for_status()
        data = r.json()
        elapsed = time.time() - start
        if "response" in data:
            ok(f"Live round-trip test succeeded ({elapsed:.1f}s) — model responded with {len(data['response'])} characters")
            return True
        fail("Model responded but with an unexpected format")
        return False
    except Exception as e:
        fail(f"Live round-trip test failed: {e}")
        return False


def run_preflight():
    print(f"\n{C.BOLD}{'='*60}{C.RESET}")
    print(f"{C.BOLD}  PRE-FLIGHT CHECKS{C.RESET}")
    print(f"{C.BOLD}{'='*60}{C.RESET}\n")

    results = []
    results.append(check_python())
    results.append(check_sympy())
    ollama_up, tags_data = check_ollama_running()
    results.append(ollama_up)
    results.append(check_model_exists(tags_data) if ollama_up else False)
    problems_ok, problems = check_problems_file()
    results.append(problems_ok)
    results.append(check_output_dir())

    if all(results) and ollama_up:
        results.append(check_live_roundtrip())
    else:
        warn("Skipping live round-trip test — fix the failures above first")
        results.append(False)

    print()
    if all(results):
        print(f"{C.GREEN}{C.BOLD}{'='*60}{C.RESET}")
        print(f"{C.GREEN}{C.BOLD}  ALL CHECKS PASSED — EVERYTHING IS WORKING{C.RESET}")
        print(f"{C.GREEN}{C.BOLD}{'='*60}{C.RESET}")
        print(f"\n{C.GREEN}You can go to sleep. This will run unattended and save every")
        print(f"problem's result to '{OUTPUT_DIR}/' as it completes — even if you")
        print(f"stop it early, finished problems are already saved.{C.RESET}\n")
        return True, problems
    else:
        print(f"{C.RED}{C.BOLD}{'='*60}{C.RESET}")
        print(f"{C.RED}{C.BOLD}  SOME CHECKS FAILED — DO NOT WALK AWAY YET{C.RESET}")
        print(f"{C.RED}{C.BOLD}{'='*60}{C.RESET}")
        print(f"\n{C.RED}Fix the [FAIL] items above and run this script again before sleeping.{C.RESET}\n")
        return False, None

# ============================================================
# LIVE STREAMING OLLAMA CALL
# ============================================================

def stream_ollama(prompt, context=None):
    """
    Streams the model's response live, printing tokens as they arrive —
    same visual experience as watching `ollama run` directly. Detects the
    `</think>` tag (which your model emits even without a visible opening
    tag) to mark the transition from thinking to the final answer.
    Returns (full_text, new_context) once the stream completes.
    """
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": True,
        "options": {
            "num_ctx": CONTEXT_SIZE,
            "temperature": 0.3,      # lower = faster, more deterministic
            "top_k": 40,
            "top_p": 0.9,
            "repeat_penalty": 1.05,
            "num_predict": 4096      # cap max output length
        }
    }
    if context is not None:
        payload["context"] = context

    full_text = ""
    new_context = None
    in_think_phase = True
    think_marker_printed = False

    print(f"{C.DIM}  (thinking...){C.RESET}")

    with requests.post(OLLAMA_GENERATE_URL, json=payload, stream=True) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            chunk_data = json.loads(line)
            chunk = chunk_data.get("response", "")
            full_text += chunk

            if in_think_phase:
                print(f"{C.DIM}{chunk}{C.RESET}", end="", flush=True)
                if "</think>" in full_text and not think_marker_printed:
                    in_think_phase = False
                    think_marker_printed = True
                    print(f"\n{C.CYAN}{C.BOLD}  --- thinking complete, writing answer ---{C.RESET}\n")
            else:
                print(chunk, end="", flush=True)

            if chunk_data.get("done"):
                new_context = chunk_data.get("context")

    print()  # newline after stream ends
    return full_text, new_context

# ============================================================
# PER-PROBLEM SOLVE LOOP
# ============================================================

def solve_problem(problem_id, problem_prompt):
    log = []
    log.append(f"=== {problem_id} ===")
    log.append(f"Started: {datetime.now().isoformat()}")
    log.append(f"\nPROMPT:\n{problem_prompt}\n")
    log.append("-" * 60)

    context = None
    current_prompt = problem_prompt
    final_answer = None
    iteration = 0
    recent_outputs = []
    MAX_ITERATIONS = 25

    while final_answer is None and iteration < MAX_ITERATIONS:
        iteration += 1
        print(f"\n{C.BOLD}--- iteration {iteration} ---{C.RESET}")
        log.append(f"\n[ITERATION {iteration}]")

        try:
            response_text, context = stream_ollama(current_prompt, context=context)
        except Exception as e:
            err = f"[FATAL ERROR calling model]: {str(e)}"
            fail(err)
            log.append(err)
            break

        log.append(response_text)

        # Quick answer check - if model gives answer in first response, take it
        if iteration == 1:
            quick_answer = re.search(r"(?:answer|result|sum)\s*(?:is|=|:)\s*(-?\d+)", response_text, re.IGNORECASE)
            if quick_answer and "verify" not in response_text.lower():
                final_answer = quick_answer.group(1)
                log.append(f"\n[QUICK ANSWER on first iteration: {final_answer}]")
                warn(f"Accepted answer from first iteration: {final_answer}")
                break

        answer_match = re.search(r"FINAL ANSWER:\s*(-?\d+)", response_text)
        if answer_match:
            final_answer = answer_match.group(1)
            ok(f"FINAL ANSWER: {final_answer}")
            log.append(f"\n[FOUND FINAL ANSWER: {final_answer}]")
            break

        tool_type, code = extract_code_block(response_text)
        if code:
            print(f"\n{C.YELLOW}{C.BOLD}  [EXECUTING {tool_type.upper()}]{C.RESET}")
            print(f"{C.YELLOW}{code}{C.RESET}")
            log.append(f"\n[EXECUTING {tool_type.upper()}]:\n{code}")
            result = TOOL_DISPATCH[tool_type](code)
            print(f"{C.CYAN}  -> {result}{C.RESET}")
            log.append(f"[{tool_type.upper()} OUTPUT]:\n{result}")
            recent_outputs.append(result)
            if len(recent_outputs) >= 3 and len(set(recent_outputs[-3:])) == 1:
                warn("LOOP DETECTED — same output 3x. Forcing model to conclude.")
                current_prompt = (
                    "You are STUCK IN A LOOP producing identical output. "
                    "Do NOT re-run the same code. Your earlier computation already "
                    "confirmed the answer. State FINAL ANSWER: [integer] NOW based "
                    "on the verified result you already have."
                )
                continue
            if tool_type == "verify":
                current_prompt = f"Verification output:\n{result}\n\nIf this confirms your answer, state it as FINAL ANSWER: [integer]. If verification reveals an error, find and fix the mistake before re-verifying."
            else:
                current_prompt = f"The {tool_type} code produced this output:\n{result}\n\nContinue your solution using this result. Use a verify block before finalizing. If you now have a verified final answer, end with 'FINAL ANSWER: [integer]'."
        else:
            if iteration >= 10:
                warn(f"Iteration {iteration} — forcing immediate answer")
                current_prompt = (
                    "MANDATORY: State your best answer NOW. Format: FINAL ANSWER: [integer]. "
                    "No more code blocks. No more verification. Answer immediately."
                )
            elif iteration >= 5:
                warn(f"Iteration {iteration} — nudging model to conclude")
                current_prompt = (
                    "You have been working on this for many iterations. "
                    "If you have already computed and verified a numerical answer, "
                    "state it NOW as 'FINAL ANSWER: [integer]'. "
                    "Do not re-derive or re-verify what you already confirmed."
                )
            else:
                warn("No code block or final answer detected — prompting model to use a tool or conclude")
                current_prompt = "If you have a final answer, verify it with a ```verify``` code block first, then state 'FINAL ANSWER: [integer]'. If you're still working, use a ```python```, ```sympy```, or ```bash``` block rather than computing by hand."
            log.append(f"\n[NO CODE OR ANSWER DETECTED — iter {iteration}, prompting to conclude]")

    if final_answer is None and iteration >= MAX_ITERATIONS:
        warn(f"Hit iteration cap ({MAX_ITERATIONS}) — attempting answer extraction from transcript")
        all_text = "\n".join(log)
        candidates = re.findall(r"FINAL ANSWER:\s*(-?\d+)", all_text)
        if not candidates:
            candidates = re.findall(r"(?:answer|sum|result)\s*(?:is|=|:)\s*(-?\d+)", all_text, re.IGNORECASE)
        if candidates:
            final_answer = candidates[-1]
            log.append(f"\n[FORCED EXIT after {iteration} iterations — extracted answer: {final_answer}]")
            ok(f"Extracted answer from transcript: {final_answer}")
        else:
            log.append(f"\n[GAVE UP after {iteration} iterations — no answer found in transcript]")
            fail(f"Could not extract answer after {iteration} iterations")

    log.append(f"\nFinished: {datetime.now().isoformat()}")
    return "\n".join(log), final_answer

# ============================================================
# MAIN
# ============================================================

def save_problem_result(pid, full_log):
    filepath = os.path.join(OUTPUT_DIR, f"{pid}.txt")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(full_log)
    return filepath


def main():
    check_only = "--check-only" in sys.argv

    print(f"{C.BOLD}Overnight Problem Runner — starting up{C.RESET}")
    passed, problems = run_preflight()

    if not passed:
        sys.exit(1)

    if check_only:
        info("--check-only flag set — exiting after pre-flight checks (no problems run).")
        sys.exit(0)

    summary = []
    total_start = time.time()

    print(f"{C.BOLD}{'='*60}{C.RESET}")
    print(f"{C.BOLD}  STARTING RUN — {len(problems)} problem(s){C.RESET}")
    print(f"{C.BOLD}{'='*60}{C.RESET}")

    completed_ids = set()
    for fname in os.listdir(OUTPUT_DIR):
        if fname.endswith(".txt") and not fname.startswith("_"):
            completed_ids.add(fname[:-4])  # strip .txt
    if completed_ids:
        info(f"  Resuming — skipping {len(completed_ids)} already-completed problem(s): {', '.join(sorted(completed_ids))}")

    try:
        # Filter out completed problems
        pending = [p for p in problems if p["id"] not in completed_ids]

        # Run up to 3 problems in parallel
        MAX_PARALLEL = 3

        with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
            # Submit all problems
            future_to_problem = {}
            for i, problem in enumerate(pending):
                future = executor.submit(solve_problem, problem["id"], problem["prompt"])
                future_to_problem[future] = (problem, i)

            # Collect results as they complete
            for future in as_completed(future_to_problem):
                problem, idx = future_to_problem[future]
                pid = problem["id"]
                print(f"\n{C.BOLD}{C.CYAN}[{idx+1}/{len(pending)}] {pid} — COMPLETED{C.RESET}")

                start = time.time()
                try:
                    full_log, answer = future.result()
                except Exception as e:
                    full_log = f"FATAL ERROR on {pid}: {str(e)}"
                    answer = None
                    fail(f"Fatal error on {pid}: {e}")

                elapsed = time.time() - start
                filepath = save_problem_result(pid, full_log)

                summary.append({"id": pid, "answer": answer, "elapsed_seconds": round(elapsed, 1), "file": filepath})
                status = f"{C.GREEN}answer={answer}{C.RESET}" if answer else f"{C.RED}no answer{C.RESET}"
                print(f"{C.BOLD}  -> {pid}: {status}, saved to {filepath}{C.RESET}")

    except KeyboardInterrupt:
        warn("\nInterrupted by user — saving progress so far before exiting.")

    total_elapsed = time.time() - total_start
    summary_path = os.path.join(OUTPUT_DIR, "_SUMMARY.json")
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\n{C.BOLD}{'='*60}{C.RESET}")
    print(f"{C.BOLD}  RUN COMPLETE — {len(summary)}/{len(problems)} problem(s) attempted{C.RESET}")
    print(f"{C.BOLD}  Total time: {total_elapsed/60:.1f} minutes{C.RESET}")
    print(f"{C.BOLD}{'='*60}{C.RESET}\n")
    for item in summary:
        status_color = C.GREEN if item["answer"] else C.RED
        print(f"  {item['id']}: {status_color}{item['answer']}{C.RESET}  ({item['elapsed_seconds']}s)")
    print(f"\nFull summary: {summary_path}\n")


if __name__ == "__main__":
    main()