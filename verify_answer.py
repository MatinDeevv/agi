#!/usr/bin/env python3
"""Answer verification for runner outputs.

The verifier is intentionally conservative: exact keys are used only for
problems we have independently audited. Everything else gets format and range
checks so the runner can continue through newly authored problems.
"""

import re


EXACT_ANSWER_KEY = {
    "quant_01": 124,
    "quant_03": 1962,
    "quant_04": 798,
    "quant_05": 4957,
    "quant_06": 3823,
    "quant_07": 903,
    "quant_09": 21206,
    "quant_10": 1835,
    "quant_11": 2,
    "quant_12": -255,
    "quant_13": 400,
    "quant_14": 10,
    "quant_15": -267,
    "quant_16": 668,
    "quant_17": 10655,
    "quant_19": 2842,
    "quant_20": 5939,
    "quant_21": 0,
    "quant_22": 2012,
    "quant_23": 907,
    "quant_24": 100,
    "quant_25": 1568,
    "quant_26": 424,
    "quant_27": 204524,
    "quant_28": 1061,
    "quant_29": 230,
    "quant_30": 0,
    "quant_31": 33,
    "quant_32": 9,
    "quant_33": 1,
    "quant_34": 66667,
    "quant_35": 380,
    "quant_36": 125,
    "quant_37": 8,
    "quant_38": 1,
    "quant_39": 250,
    "quant_40": 328,
    "quant_41": 1500,
    "quant_42": 196,
    "quant_43": 7160,
    "quant_44": 7397,
    "quant_45": 6994,
    "quant_46": 5200,
    "quant_47": 23,
    "quant_48": 500,
    "quant_49": 2500,
    "quant_50": 320,
    "quant_51": 8500,
    "quant_52": 300,
    "quant_53": 0,
    "quant_54": 8808,
    "quant_55": 9051,
    "quant_56": 0,
    "quant_57": 6721,
    "quant_58": 804,
    "quant_59": 510,
    "quant_60": 3111,
    "quant_61": 11184768,
    "quant_62": 22,
    "quant_63": 1516,
    "quant_64": 2425000,
    "quant_65": 64,
    "quant_66": 55556,
    "quant_67": 10,
    "quant_68": 65,
    "quant_69": 2,
    "quant_70": 1137,
    "quant_71": 90,
    "quant_72": 256,
    "quant_73": 2000,
    "quant_74": 4883,
    "quant_75": 20,
    "quant_76": 4,
    "quant_77": 830,
    "quant_78": 270,
    "quant_79": 4000,
    "quant_80": 4096,
    "quant_81": 379,
    "quant_82": 284,
    "quant_83": 41,
    "quant_84": 5200,
    "quant_85": 300,
    "quant_86": 350,
    "quant_87": 2200,
    "quant_88": 2448,
    "quant_89": 6400,
    "quant_90": 280,
    "quant_91": 2800,
    "quant_92": 86,
    "quant_93": 1030,
    "quant_94": 220,
    "quant_95": 2340,
    "quant_96": 5375,
    "quant_97": 1010,
    "quant_98": 360,
    "quant_99": 6,
    "quant_100": 30,
    "quant_201": 20639,
    "quant_202": 1398,
    "quant_203": 598,
}


def _normalized(text):
    return (
        text.lower()
        .replace("×", "x")
        .replace("ã—", "x")
        .replace("Ã—", "x")
        .replace("multiplied by", "multiply by")
    )


def verify_answer(problem_text, answer, problem_id=None):
    """Return (is_valid, message) for an extracted integer answer."""
    if answer is None:
        return False, "No answer extracted"

    try:
        ans_int = int(answer)
    except Exception:
        return False, "Answer not an integer"

    if problem_id in EXACT_ANSWER_KEY:
        expected = EXACT_ANSWER_KEY[problem_id]
        if ans_int != expected:
            return False, f"Expected {expected}, got {ans_int}"
        return True, "Exact audited answer match"

    text = _normalized(problem_text)

    multipliers = re.findall(r"(?:express|multiply|times)\s+(?:as|by|x)\s+(\d+)", text, re.I)
    if multipliers:
        max_mult = max(int(m) for m in multipliers)
        if abs(ans_int) > max_mult * 100000:
            return False, f"Answer {ans_int} too large for multiplier {max_mult}"

    if ("percentage" in text or "percent" in text) and re.search(r"(?:x|multiply by)\s*100\b", text):
        if ans_int < -10000 or ans_int > 10000:
            return False, f"Percentage x 100 = {ans_int} out of range"

    if "probability" in text and re.search(r"(?:x|multiply by)\s*10000\b", text):
        if ans_int < 0 or ans_int > 10000:
            return False, f"Probability x 10000 = {ans_int} out of range"

    if "ratio" in text and re.search(r"(?:x|multiply by)\s*1000\b", text):
        if ans_int < -5000 or ans_int > 5000:
            return False, f"Ratio x 1000 = {ans_int} seems extreme"

    return True, "Pass"


if __name__ == "__main__":
    tests = [
        ("quant_46", "52", False),
        ("quant_46", "5200", True),
        ("quant_96", "54", False),
        ("quant_96", "5375", True),
        (None, "5200", True),
    ]
    for pid, answer, expected in tests:
        ok, msg = verify_answer("Express as percentage x 100", answer, pid)
        status = "PASS" if ok == expected else "FAIL"
        print(f"{status} {pid} {answer}: {msg}")
