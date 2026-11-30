"""Quiz handling in application code, without the model.

While the learning state is QUIZZING, the student's input goes straight to
the server's `submit_answer` tool, and fixed texts show the verdict and the
next question. After the last answer the quiz is finished and the next
state is decided by the server; the result is then handed to the model,
which gives feedback on the mistakes.

This exists because a live test showed the model did not reliably call
`submit_answer` and sometimes invented questions. Grading and progression
must not depend on that.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

# Tools the application calls itself; they are hidden from the model.
APP_CONTROLLED_TOOLS = frozenset({"submit_answer", "finish_quiz", "continue_after_assessment"})

TEXTS = {
    "sv": {
        "question": "Fråga {number}/{of}: {text}",
        "simplify": "Förkorta {fraction} så långt det går",
        "correct": "✓ Rätt!",
        "wrong": "✗ Inte rätt.",
        "not_lowest_terms": "✗ Värdet stämmer, men bråket kan förkortas mer.",
        "unreadable": "Jag kunde inte läsa svaret. Skriv ett tal, t.ex. 3/4, 1 1/2 eller 0,75.",
        "result": "Resultat: {correct} av {total} rätt.",
        "error": "Något gick fel med quizet ({detail}).",
    },
    "en": {
        "question": "Question {number}/{of}: {text}",
        "simplify": "Simplify {fraction} as far as possible",
        "correct": "✓ Correct!",
        "wrong": "✗ Not correct.",
        "not_lowest_terms": "✗ The value is right, but the fraction can be simplified further.",
        "unreadable": "I could not read the answer. Write a number, e.g. 3/4, 1 1/2 or 0.75.",
        "result": "Result: {correct} of {total} correct.",
        "error": "Something went wrong with the quiz ({detail}).",
    },
}


class InternalToolCaller(Protocol):
    async def call_internal(self, name: str, arguments: dict[str, Any]) -> str: ...


@dataclass(frozen=True)
class QuizStep:
    lines: list[str] = field(default_factory=list)
    # Set when the quiz has finished: a note for the model with the server's result.
    model_note: str | None = None


def localize_question(text: str, language: str) -> str:
    """Turn the server's question text into a readable question for the student."""
    if text.startswith("Simplify "):
        return TEXTS[language]["simplify"].format(fraction=text.removeprefix("Simplify "))
    parts = text.split(" ")
    if len(parts) == 3:
        left, operator, right = parts
        symbol = {"*": "·", "/": "÷"}.get(operator, operator)
        return f"{left} {symbol} {right} = ?"
    return text


def question_line(question: dict[str, Any], language: str) -> str:
    return TEXTS[language]["question"].format(
        number=question["number"],
        of=question["of"],
        text=localize_question(question["text"], language),
    )


class QuizFlow:
    def __init__(self, tools: InternalToolCaller, language: str):
        self._tools = tools
        self._language = language
        self._texts = TEXTS[language]

    async def _call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return json.loads(await self._tools.call_internal(name, arguments or {}))

    async def _progress(self) -> dict[str, Any]:
        return await self._call("get_learning_progress")

    async def is_active(self) -> bool:
        return (await self._progress()).get("state") == "QUIZZING"

    async def current_question_line(self) -> str | None:
        """The question to show now, or None if no quiz is running."""
        progress = await self._progress()
        question = progress.get("current_question")
        if progress.get("state") != "QUIZZING" or not question:
            return None
        return question_line(question, self._language)

    async def answer(self, text: str) -> QuizStep:
        """Grade one answer in code and return what to show next."""
        result = await self._call("submit_answer", {"answer": text})
        if "error" in result:
            return QuizStep(lines=[self._texts["error"].format(detail=result["error"])])

        if not result.get("recorded"):
            lines = [self._texts["unreadable"]]
        else:
            verdict = "correct" if result["correct"] else result["reason"]
            lines = [self._texts.get(verdict, self._texts["wrong"])]

        next_question = result.get("next_question")
        if next_question:
            lines.append(question_line(next_question, self._language))
            return QuizStep(lines=lines)

        return await self._finish(lines)

    async def _finish(self, lines: list[str]) -> QuizStep:
        assessment = await self._call("finish_quiz")
        if "error" in assessment:
            return QuizStep(lines=[*lines, self._texts["error"].format(detail=assessment["error"])])
        moved = await self._call("continue_after_assessment")
        lines.append(
            self._texts["result"].format(correct=assessment["correct"], total=assessment["total"])
        )
        note = (
            "The quiz has finished. This result comes from the server and is authoritative; "
            "the application has already shown the score to the student.\n"
            f"Quiz result: {json.dumps(assessment, ensure_ascii=False)}\n"
            f"New learning state decided by the server: {json.dumps(moved, ensure_ascii=False)}\n"
            "Briefly go through the mistakes using the expected answers, then continue "
            "according to the new state."
        )
        return QuizStep(lines=lines, model_note=note)
