"""From a rating gap to probabilities: ordered logit for win/draw/loss, Poisson for goals.

Only numpy here, because the Streamlit app imports this file too.
"""
from math import factorial

import numpy as np

MAX_GOALS = 10


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def outcome_probs(gap, slope, draw_width):
    """Columns home, draw, away. draw_width controls how wide the draw zone is."""
    gap = np.asarray(gap, dtype=float)
    home = _sigmoid(slope * gap - draw_width)
    away = _sigmoid(-slope * gap - draw_width)
    return np.column_stack([home, 1 - home - away, away])


def goal_means(gap, base, slope):
    """Expected goals of both teams. base is the log of goals between equal teams."""
    gap = np.asarray(gap, dtype=float)
    return np.exp(base + slope * gap), np.exp(base - slope * gap)


def score_matrix(mean_home, mean_away, max_goals=MAX_GOALS):
    """Probability of every scoreline, rows = home goals, columns = away goals."""
    goals = np.arange(max_goals + 1)
    fact = np.array([factorial(g) for g in goals], dtype=float)
    home = np.exp(-mean_home) * mean_home ** goals / fact
    away = np.exp(-mean_away) * mean_away ** goals / fact
    matrix = np.outer(home, away)
    return matrix / matrix.sum()


def matrix_to_outcome(matrix):
    """Home win, draw and away win probability of a score matrix."""
    return float(np.tril(matrix, -1).sum()), float(np.trace(matrix)), float(np.triu(matrix, 1).sum())


def poisson_outcomes(mean_home, mean_away, max_goals=MAX_GOALS):
    """matrix_to_outcome for many matches at once."""
    return np.array([matrix_to_outcome(score_matrix(h, a, max_goals)) for h, a in zip(mean_home, mean_away)])
