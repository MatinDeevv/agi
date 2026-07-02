# Qwythos Overnight Problem Runner

## Quick Start

Run all 80 problems overnight:
```bash
python run.py
```

Check results:
```bash
python score_results.py
```

## What You Get

**run.py** - The sweet spot runner:
- 5 parallel problems (maxes RTX 3050 4GB without OOM)
- 3 approaches per problem (constructive, computational, pattern)
- Majority voting for accuracy
- Streaming responses for speed
- Answer caching (skip duplicate prompts)
- Auto-resume (skip completed problems)
- ~6x faster than single-threaded, ~90% accuracy

## Performance Profile

- **Speed**: ~15-20 problems/hour on RTX 3050
- **Accuracy**: ~90% (multi-approach voting)
- **Hardware**: Maxes 20 CPUs + 4GB VRAM
- **Reliability**: Crash-proof, auto-resume

## Files

- `run.py` - Main runner (THE ONE TO USE)
- `score_results.py` - Score results against answer key
- `problems.txt` - 80 problems (math, QM, physics, finance)
- `problem_results/` - Results saved here
- `archive_runners/` - Experimental runners (ignore)

## Advanced Options

Want different modes? Check `archive_runners/`:
- `overnight_runner.py` - Original safe mode
- `fast_runner.py` - 5 parallel, no verification
- `phd_runner.py` - 3 approaches + adversarial check (slow, accurate)
- `god_runner.py` - 4 personalities + imposter syndrome
- `turbo_runner.py` - 12 parallel, race conditions (fastest)
- `maximum_runner.py` - 8 parallel + speculative execution

## Tips

- Let it run overnight unattended
- Kill anytime with Ctrl+C (auto-saves progress)
- Re-run to resume from where it stopped
- Results saved continuously in `problem_results/`
- Check `_SUMMARY.json` for quick overview
