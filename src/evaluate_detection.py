"""Compare the rule-based sponsor labels with reference labels (100 random videos).

The reference labels were made by Claude (AI) from the text, not by an independent person.
To use your own, fill in the human_label column of data/raw/eval/holdout_sample.csv and re-run.

Precision: of the videos the rules called sponsored, how many really were?
Recall:    of the videos that really were sponsored, how many did the rules catch?
"Unsure" labels are left out of the scores and reported separately.

Run:  .venv/bin/python src/evaluate_detection.py [--preview]
"""

import sys

import pandas as pd

from db import ROOT, connect


def main(preview: bool):
    name = "holdout_sample.csv" if "--holdout" in sys.argv else "hand_label_sample.csv"
    labels = pd.read_csv(ROOT / "data" / "raw" / "eval" / name)
    print(f"Evaluating on {name}")
    if preview:
        det = pd.read_csv(ROOT / "data" / "raw" / "sponsor_detection_preview.csv")
    else:
        det = pd.read_sql_query("SELECT * FROM sponsor_detection", connect())
    df = labels.merge(det, on="video_id")
    # The reference labels judge the TEXT, so compare against the text signal only (not the paid box)
    df["rules_say"] = df.signal_level.notna().map({True: "sponsored", False: "not_sponsored"})

    sure = df[df.human_label != "unsure"]
    tp = ((sure.rules_say == "sponsored") & (sure.human_label == "sponsored")).sum()
    fp = ((sure.rules_say == "sponsored") & (sure.human_label == "not_sponsored")).sum()
    fn = ((sure.rules_say == "not_sponsored") & (sure.human_label == "sponsored")).sum()
    tn = ((sure.rules_say == "not_sponsored") & (sure.human_label == "not_sponsored")).sum()
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    accuracy = (tp + tn) / len(sure)

    print(f"Scored on {len(sure)} clear-cut videos ({(df.human_label == 'unsure').sum()} 'unsure' left out)\n")
    print("                     hand: sponsored   hand: not")
    print(f"rules: sponsored      {tp:>8}          {fp:>5}")
    print(f"rules: not            {fn:>8}          {tn:>5}\n")
    print(f"Precision {precision:.0%} | Recall {recall:.0%} | Accuracy {accuracy:.0%}")

    for name, mask in [("FALSE ALARMS (rules said sponsored, hand said not)",
                        (sure.rules_say == "sponsored") & (sure.human_label == "not_sponsored")),
                       ("MISSES (hand said sponsored, rules said not)",
                        (sure.rules_say == "not_sponsored") & (sure.human_label == "sponsored"))]:
        print(f"\n{name}:")
        for r in sure[mask].itertuples():
            print(f"  #{r.n} {r.handle}: {str(r.matched_line)[:110] or r.title[:60]}")

    print("\nUNSURE videos, what the rules said:")
    for r in df[df.human_label == "unsure"].itertuples():
        print(f"  #{r.n} {r.handle}: rules={r.rules_say}  ({r.label_note})")


if __name__ == "__main__":
    main(preview="--preview" in sys.argv)
