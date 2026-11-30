"""Learning states and the transitions allowed between them.

The model may *suggest* moving on, but only transitions listed here can
happen, and the session checks the evidence (quiz results) before using
them. This keeps progression rules in code rather than in prompts.
"""

from enum import StrEnum


class LearningState(StrEnum):
    ONBOARDING = "ONBOARDING"
    STUDY_PLANNING = "STUDY_PLANNING"
    TEACHING = "TEACHING"
    QUIZZING = "QUIZZING"
    ASSESSMENT = "ASSESSMENT"
    RETEACHING = "RETEACHING"
    COMPLETED = "COMPLETED"


ALLOWED_TRANSITIONS: dict[LearningState, frozenset[LearningState]] = {
    LearningState.ONBOARDING: frozenset({LearningState.STUDY_PLANNING}),
    LearningState.STUDY_PLANNING: frozenset({LearningState.TEACHING}),
    LearningState.TEACHING: frozenset({LearningState.QUIZZING}),
    LearningState.QUIZZING: frozenset({LearningState.ASSESSMENT}),
    # Mastered: next section (TEACHING) or COMPLETED. Not mastered: RETEACHING.
    LearningState.ASSESSMENT: frozenset(
        {LearningState.TEACHING, LearningState.RETEACHING, LearningState.COMPLETED}
    ),
    LearningState.RETEACHING: frozenset({LearningState.QUIZZING}),
    LearningState.COMPLETED: frozenset(),
}


class LearningFlowError(Exception):
    """Raised when an action is not allowed in the current state.

    The message is safe to show to the model so it can correct itself.
    """


def check_transition(current: LearningState, target: LearningState) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise LearningFlowError(f"Cannot go from {current} to {target}.")
