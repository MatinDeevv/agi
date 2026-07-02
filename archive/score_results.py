"""Score problem results against known answer key."""
import json, os, sys

ANSWER_KEY = {"math_01": "3376", "math_02": "-15"}
SUMMARY_PATH = os.path.join(os.path.dirname(__file__), "problem_results", "_SUMMARY.json")

def main():
    if not os.path.exists(SUMMARY_PATH):
        sys.exit(f"ERROR: {SUMMARY_PATH} not found")
    with open(SUMMARY_PATH) as f:
        results = json.load(f)
    if not results:
        sys.exit("No results to score.")

    correct, wrong, no_answer, unverified, times = 0, [], [], [], []
    hit_cap = solved_clean = 0

    for r in results:
        pid, answer, elapsed = r["id"], r.get("answer"), r.get("elapsed_seconds", 0)
        times.append((pid, elapsed))
        # Check if hit iteration cap by reading the result file
        rfile = os.path.join(os.path.dirname(__file__), r.get("file", ""))
        gave_up = False
        if os.path.exists(rfile):
            with open(rfile) as rf:
                gave_up = "GAVE UP" in rf.read()[-200:]
        if gave_up or answer is None:
            hit_cap += 1
            no_answer.append(pid)
            continue
        solved_clean += 1
        expected = ANSWER_KEY.get(pid)
        if expected is None:
            unverified.append(pid)
        elif str(answer).strip() == str(expected).strip():
            correct += 1
        else:
            wrong.append((pid, answer, expected))

    verifiable = correct + len(wrong)
    total = len(results)
    print("=" * 50)
    print(f"  SCORING REPORT  ({total} problems)")
    print("=" * 50)
    if verifiable:
        print(f"  Correct:    {correct}/{verifiable} ({100*correct/verifiable:.1f}%)")
    for pid, got, exp in wrong:
        print(f"    WRONG  {pid}: got {got}, expected {exp}")
    if no_answer:
        print(f"  No answer:  {no_answer}")
    if unverified:
        print(f"  Unverified: {unverified}")
    print(f"\n  Solved cleanly:    {solved_clean}")
    print(f"  Hit iteration cap: {hit_cap}\n")
    if times:
        avg = sum(t for _, t in times) / len(times)
        fastest = min(times, key=lambda x: x[1])
        slowest = max(times, key=lambda x: x[1])
        print(f"  Avg time:  {avg:.1f}s")
        print(f"  Fastest:   {fastest[0]} ({fastest[1]:.1f}s)")
        print(f"  Slowest:   {slowest[0]} ({slowest[1]:.1f}s)")
    print("=" * 50)

if __name__ == "__main__":
    main()
