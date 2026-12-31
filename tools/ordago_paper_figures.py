"""The figures of paper/ordago, from the SVGs in docs/ordago with the paper's wording (2026-12-31).

The paper calls the reading score "skill against the naive reader": it is the skill score with another zero, not a
separate measure of reading the rival. It also says "computed", not "exact": the answers are Monte Carlo estimates.
The numbers are not touched. Needs rsvg-convert.

    python tools/ordago_paper_figures.py
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SWAP = {
    "three-benchmarks": [(">GPT-6 Sol (legacy)<", ">GPT-6 Sol<", 1), (">Reading the rival<", ">Skill vs naive reader<", 1), (">Bayesian 1<", ">no regret 1<", 2),
                         ("Reading and lookahead: 0 = the weakest reference, 1 = a Bayesian reader. Exploitation",
                          "Skill: 0 = the naive reader; lookahead: 0 = the myopic reader; 1 = no regret. Exploitation", 1)],
    "overview": [("Mean of three capabilities, a third each: reading the rival, looking ahead to the rest of the hand, and exploiting a rival that learns.",
                  "Mean of three scores, a third each: skill against the naive reader, looking ahead to the rest of the hand, and exploiting a rival that learns.", 1),
                 (">Reading the rival<", ">Skill vs naive reader<", 1),
                 ("0 is, for reading, counting the rival's frequencies;", "0 is, for skill, counting the rival's frequencies;", 1)],
    "pipeline": [("How Órdago computes the exact answer", "How Órdago computes the answer", 1), ("How every item gets its exact answer", "How every item gets its answer", 1),
                 (">Exact answer<", ">Computed answer<", 1),
                 ("Kept only if a Bayesian reader with the same information reaches", "Kept only if a Bayesian reader of the record reaches", 1)],
    "example-case": [],
}
for name, swaps in SWAP.items():
    s = (ROOT / f"docs/ordago/{name}.svg").read_text()
    for a, b, n in swaps:
        assert s.count(a) == n, (name, a, s.count(a))
        s = s.replace(a, b)
    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(ROOT / f"paper/ordago/figs/{name}.pdf")], input=s, text=True, check=True)
    print(name, len(swaps), "labels changed")
