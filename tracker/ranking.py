"""Sort a posting into a role category from its title, so AI/ML and SWE come before the rest."""

from __future__ import annotations

import re

_ML = re.compile(r"machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|\bllms?\b|\bnlp\b|"
                 r"computer vision|perception|reinforcement|data scien|applied scien|research (?:scientist|engineer)", re.I)
_SWE = re.compile(r"software|\bswe\b|\bsde\b|developer|full[- ]?stack|front[- ]?end|back[- ]?end|firmware|embedded|"
                  r"devops|\bsre\b|infrastructure|cloud|platform engineer|data engineer|security engineer|"
                  r"\bios\b|android|robotics|programmer|compiler", re.I)


def category(title: str) -> str:
    return "AI/ML" if _ML.search(title) else "SWE" if _SWE.search(title) else "Other"
