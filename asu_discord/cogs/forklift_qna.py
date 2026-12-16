import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

CREATEAI_QUERY_URL = "https://api-main.aiml.asu.edu/query"
DEFAULT_TIMEOUT = 60
RATING_PROMPT = (
    "We're still improving our answers! Please rate the quality of the answer."
)

SYSTEM_PROMPT = (Path(__file__).parent / "combined_forkman_system_prompt.md").read_text(
    encoding="utf-8"
)

class ForkmanQNA:
    def __init__(self, token: str, url: str = CREATEAI_QUERY_URL) -> None:
        """
        :param token: CreateAI project service token.
        :param url: CreateAI query endpoint.
        """
        self.token = token.strip()
        self.url = url

    @staticmethod
    def build_query(
        thread_title: str,
        message_content: str,
        history: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        """
        Matches the Go logic: channel.Name + " " + msg.Content.
        With history, earlier (speaker, text) turns are prepended as a transcript.
        """
        query = f"{thread_title} {message_content}".strip()
        if history:
            transcript = "\n\n".join(f"{speaker}: {text}" for speaker, text in history)
            query = (
                f"Conversation so far:\n{transcript}\n\n"
                f"Answer the user's latest message:\n{query}"
            )
        logger.debug(
            "Built ForkmanQNA query (thread=%s, length=%s)", thread_title, len(query)
        )
        return query

    def get_answer(
        self,
        thread_title: str,
        message_content: str,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        history: Optional[List[Tuple[str, str]]] = None,
    ) -> Dict[str, Any]:
        """
        Query CreateAI and return a structured result.

        :param thread_title: Equivalent to the Discord thread name.
        :param message_content: The actual user question/content.
        :param user_id: Optional user ID, used for logging.
        :param session_id: Optional session ID, used for logging.
        :param history: Optional earlier (speaker, text) turns of the conversation.
        :return: dict with keys:
            - ok: bool
            - full_message: str (separator + answer OR error message)
            - answer: Optional[str]
            - rating_prompt: Optional[str]
            - raw_response: Optional[dict] (CreateAI raw response when one was received)
        """
        query = self.build_query(thread_title, message_content, history)
        logger.debug(
            "Submitting query to CreateAI (thread=%s, user=%s, session=%s)",
            thread_title,
            user_id,
            session_id,
        )

        try:
            resp = requests.post(
                self.url,
                json={
                    "query": query,
                    # Required by CreateAI: without this, the project's own
                    # instructions are used and model_params is ignored.
                    "request_source": "override_params",
                    "model_params": {"system_prompt": SYSTEM_PROMPT},
                },
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/json",
                },
                timeout=DEFAULT_TIMEOUT,
            )
            resp.raise_for_status()
            response = resp.json()
        except (requests.RequestException, ValueError):
            logger.exception("CreateAI query failed (thread=%s)", thread_title)
            return {
                "ok": False,
                "full_message": (
                    "Uh oh, I couldn't find an answer to your question. "
                    "Please try again later or ping a moderator."
                ),
                "answer": None,
                "rating_prompt": None,
                "raw_response": None,
            }

        answer_text = (response or {}).get("response")

        if not answer_text:
            logger.info(
                "CreateAI response did not include answer text (thread=%s, user=%s)",
                thread_title,
                user_id,
            )
            return {
                "ok": False,
                "full_message": (
                    "Uh oh, I couldn't find an answer to your question. Please try again later."
                ),
                "answer": None,
                "rating_prompt": None,
                "raw_response": response,
            }

        full_message = "\n----------------------\n" + answer_text
        rating_prompt = RATING_PROMPT
        logger.debug(
            "Returning ForkmanQNA answer (thread=%s, user=%s, chars=%s)",
            thread_title,
            user_id,
            len(answer_text),
        )

        return {
            "ok": True,
            "full_message": full_message,
            "answer": answer_text,
            "rating_prompt": rating_prompt,
            "raw_response": response,
        }
