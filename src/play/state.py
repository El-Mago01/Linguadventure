from typing_extensions import NotRequired, TypedDict
from typing import Annotated, Literal
from langgraph.graph.message import add_messages


class State(TypedDict):
    messages: Annotated[list, add_messages] # Annotated[type, information that tells Langgraph what function to execute ádd_messages]
    corrections: Annotated[list, add_messages]
    session_evaluation: dict
    scene_info: dict
    goal_achieved: bool
    max_cycle_achieved: bool
    attempt_ended: bool
    scene_completed: bool
    next_scene_unlocked: bool
    adventure_completed: bool
    adventure_id: int
    scene_id: int
    student_id: int
    attempt_id: NotRequired[int]
    attempt_number: NotRequired[int]
