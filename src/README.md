Technology learnings:
1. Use of @staticmethod for DataManager-class methods
2. Use of Flask - ORM
3. Use of Flask - BluePrints
4. Use of flask_login - login_required to ensure user authentication of whom is accessing the route using @login_required
5. Sending POST Message from javascript to Flask using fetch API
6. Working with password hashing using werkzeug.security
7. Use of Flash to send a message to the frontend
8. Declaration of an optional dict parameter in function definition get_all_student_adventures(student_id: int, sorting_command: **dict|None=None**)
9. Use of Annotated type for a [list, add_messages] pair. 
10. Use of TypedDict for State type
11. Use of BaseModel for Transcript type
12. Use of Literal type for role parameter in prompt_generator function
13. Use of LangChain for prompt generation
14. Use of LangGraph StateGraph for agent orchestration
15. Use of LangFuse for observation. Currently without CallbackHandler