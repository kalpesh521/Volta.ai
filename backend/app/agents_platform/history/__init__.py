"""
Conversation history (tracker 3.7, decision Y10): the screen's list of earlier chats and what was said in them.

Off by default (`AI_HISTORY_STORE_ANSWERS=false`). Until the product decides that answers may be stored, nothing in this
package writes anything and its endpoints answer 404 `history_disabled`. The thread memory in the LangGraph checkpoint
keeps *questions* only (see `memory.py`), which is why a history screen needs this separate, deliberate store.
"""
