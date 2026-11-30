"""One student's learning session: profile, plan, quizzes and progress.

Every action checks the current state, and progression to the next section
requires recorded quiz evidence that meets the section's mastery criterion.
State lives in memory; persistence is added in a later phase.
"""

import random
from dataclasses import dataclass, field
from typing import Any

from mcp_server.learning.curriculum import (
    FRACTIONS_CURRICULUM,
    SUPPORTED_GRADES,
    Section,
)
from mcp_server.learning.quiz import Question, generate_quiz, grade
from mcp_server.learning.state import LearningFlowError, LearningState, check_transition

MAX_GOAL_CHARS = 200


@dataclass
class QuizAttempt:
    section_id: str
    questions: list[Question]
    answers: dict[str, str] = field(default_factory=dict)
    results: dict[str, bool] = field(default_factory=dict)

    @property
    def correct_count(self) -> int:
        return sum(self.results.values())

    @property
    def is_complete(self) -> bool:
        return len(self.results) == len(self.questions)


@dataclass(frozen=True)
class StudentProfile:
    grade: int
    goal: str


class LearningSession:
    def __init__(self, curriculum: tuple[Section, ...] = FRACTIONS_CURRICULUM, seed: int | None = None):
        self.curriculum = curriculum
        self.state = LearningState.ONBOARDING
        self.profile: StudentProfile | None = None
        self.section_index = 0
        self.attempts: list[QuizAttempt] = []
        self.mastered_sections: list[str] = []
        self._rng = random.Random(seed)

    # --- helpers -----------------------------------------------------------

    @property
    def current_section(self) -> Section:
        return self.curriculum[self.section_index]

    @property
    def current_attempt(self) -> QuizAttempt | None:
        return self.attempts[-1] if self.attempts else None

    def _require(self, *states: LearningState) -> None:
        if self.state not in states:
            allowed = ", ".join(states)
            raise LearningFlowError(f"Not allowed in state {self.state}; requires {allowed}.")

    def _move_to(self, target: LearningState) -> None:
        check_transition(self.state, target)
        self.state = target

    # --- actions -----------------------------------------------------------

    def save_profile(self, grade: int, goal: str) -> dict[str, Any]:
        """ONBOARDING -> STUDY_PLANNING. Only grade and goal; no personal data."""
        self._require(LearningState.ONBOARDING)
        if grade not in SUPPORTED_GRADES:
            raise LearningFlowError(
                f"Grade must be {SUPPORTED_GRADES.start}-{SUPPORTED_GRADES.stop - 1}."
            )
        goal = goal.strip()
        if not goal or len(goal) > MAX_GOAL_CHARS:
            raise LearningFlowError(f"Goal must be 1-{MAX_GOAL_CHARS} characters.")
        self.profile = StudentProfile(grade=grade, goal=goal)
        self._move_to(LearningState.STUDY_PLANNING)
        return self.study_plan()

    def study_plan(self) -> dict[str, Any]:
        return {
            "subject": "Fractions",
            "sections": [
                {
                    "number": number,
                    "id": section.id,
                    "title": section.title,
                    "objectives": list(section.objectives),
                    "mastery_criterion": section.mastery_criterion,
                    "mastered": section.id in self.mastered_sections,
                }
                for number, section in enumerate(self.curriculum, start=1)
            ],
        }

    def start_studying(self) -> dict[str, Any]:
        """STUDY_PLANNING -> TEACHING of the first section."""
        self._require(LearningState.STUDY_PLANNING)
        self._move_to(LearningState.TEACHING)
        return self.current_section_info()

    def current_section_info(self) -> dict[str, Any]:
        section = self.current_section
        return {
            "number": self.section_index + 1,
            "of": len(self.curriculum),
            "id": section.id,
            "title": section.title,
            "objectives": list(section.objectives),
            "mastery_criterion": section.mastery_criterion,
        }

    def start_quiz(self) -> dict[str, Any]:
        """TEACHING or RETEACHING -> QUIZZING with a new set of questions.

        The questions are not returned here; the current one is available from
        `progress()` and the next one comes with each answer, so questions are
        asked one at a time and in order.
        """
        self._require(LearningState.TEACHING, LearningState.RETEACHING)
        section = self.current_section
        attempt_number = sum(a.section_id == section.id for a in self.attempts) + 1
        questions = generate_quiz(
            section.quiz_kind, section.quiz_size, self._rng, f"{section.id}-{attempt_number}"
        )
        self.attempts.append(QuizAttempt(section_id=section.id, questions=questions))
        self._move_to(LearningState.QUIZZING)
        return {
            "section": section.title,
            "question_count": len(questions),
            "mastery_criterion": section.mastery_criterion,
            "state": self.state,
        }

    def _next_question(self) -> Question | None:
        attempt = self.current_attempt
        return next((q for q in attempt.questions if q.id not in attempt.results), None)

    def _next_question_info(self) -> dict[str, Any] | None:
        question = self._next_question()
        if question is None:
            return None
        questions = self.current_attempt.questions
        return {"number": questions.index(question) + 1, "of": len(questions), "text": question.text}

    def submit_answer(self, answer: str) -> dict[str, Any]:
        """Grade the answer to the current question in code.

        An unreadable answer is not recorded, so the student can try again.
        """
        self._require(LearningState.QUIZZING)
        attempt = self.current_attempt
        question = self._next_question()
        if question is None:
            raise LearningFlowError("All questions are answered; finish the quiz.")

        graded = grade(question, answer)
        if graded.reason == "unreadable":
            return {
                "question": question.text,
                "recorded": False,
                "reason": graded.reason,
                "hint": "Answer with a number such as 3/4, 1 1/2 or 0.75.",
                "next_question": self._next_question_info(),  # still the same question
            }

        attempt.answers[question.id] = answer
        attempt.results[question.id] = graded.correct
        return {
            "question": question.text,
            "recorded": True,
            "correct": graded.correct,
            "reason": graded.reason,
            "answered": len(attempt.results),
            "of": len(attempt.questions),
            "next_question": self._next_question_info(),
        }

    def finish_quiz(self) -> dict[str, Any]:
        """QUIZZING -> ASSESSMENT. Requires every question to be answered."""
        self._require(LearningState.QUIZZING)
        attempt = self.current_attempt
        if not attempt.is_complete:
            missing = len(attempt.questions) - len(attempt.results)
            raise LearningFlowError(f"{missing} unanswered question(s) left.")
        self._move_to(LearningState.ASSESSMENT)
        return self.assessment()

    def assessment(self) -> dict[str, Any]:
        self._require(LearningState.ASSESSMENT)
        attempt = self.current_attempt
        section = self.current_section
        return {
            "section": section.title,
            "correct": attempt.correct_count,
            "total": len(attempt.questions),
            "mastered": attempt.correct_count >= section.required_correct,
            "mastery_criterion": section.mastery_criterion,
            # Revealed only after the quiz is finished, for feedback on mistakes.
            "questions": [
                {
                    "text": q.text,
                    "student_answer": attempt.answers[q.id],
                    "correct": attempt.results[q.id],
                    "expected": str(q.expected),
                }
                for q in attempt.questions
            ],
        }

    def continue_after_assessment(self) -> dict[str, Any]:
        """ASSESSMENT -> next section, COMPLETED or RETEACHING, decided by quiz evidence."""
        self._require(LearningState.ASSESSMENT)
        attempt = self.current_attempt
        section = self.current_section

        if attempt.correct_count < section.required_correct:
            self._move_to(LearningState.RETEACHING)
            return {"state": self.state, "section": self.current_section_info()}

        self.mastered_sections.append(section.id)
        if self.section_index + 1 == len(self.curriculum):
            self._move_to(LearningState.COMPLETED)
            return {"state": self.state, "mastered_sections": list(self.mastered_sections)}

        self.section_index += 1
        self._move_to(LearningState.TEACHING)
        return {"state": self.state, "section": self.current_section_info()}

    def progress(self) -> dict[str, Any]:
        """Overview, including knowledge gaps (wrong answers) per section."""
        gaps: dict[str, list[str]] = {}
        for attempt in self.attempts:
            for q in attempt.questions:
                if attempt.results.get(q.id) is False:
                    gaps.setdefault(attempt.section_id, []).append(q.text)
        return {
            "state": self.state,
            "grade": self.profile.grade if self.profile else None,
            "goal": self.profile.goal if self.profile else None,
            "current_section": (
                None if self.state in (LearningState.ONBOARDING, LearningState.STUDY_PLANNING)
                else self.current_section_info()
            ),
            "mastered_sections": list(self.mastered_sections),
            "current_question": (
                self._next_question_info() if self.state == LearningState.QUIZZING else None
            ),
            "quiz_attempts": [
                {"section_id": a.section_id, "correct": a.correct_count, "total": len(a.questions)}
                for a in self.attempts
                if a.is_complete
            ],
            "knowledge_gaps": gaps,
        }
