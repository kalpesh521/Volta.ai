"""
Conversation history (tracker 3.7, decision Y10): the screen's list of earlier chats and what was said in them.

On by default (decision Y10, 2026-12-12): masked turns are kept AI_HISTORY_RETENTION_DAYS (30), each user can switch saving
off (`users.assistant_history_enabled`), delete and export. The server switch `AI_HISTORY_STORE_ANSWERS=false` turns the
whole store off: nothing is written and the endpoints answer 404 `history_disabled`. The thread memory in the LangGraph checkpoint
keeps *questions* only (see `memory.py`), which is why a history screen needs this separate, deliberate store.
"""
