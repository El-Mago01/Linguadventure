"""
This module contains the handling of adventure and Student data which is modeled in the model-module.
It creates an abstraction layer for the app-module by providing an interface tailored for
the storage of the data or fetching of adventure related data externally by adventure_data_fetcher-module.
The service requests will come from the app-module. The data_manager takes of the fulfillment
of these requests by using the partners models and adventure_data_fetcher.
"""

import logging

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from src.adventures.data_manager import AdventureDataManager
from src.site_landing.data_manager import StudentDataManager
from sqlalchemy import and_

from src.models import db, Session, Message
from src.play.state import State

from support_functions import field_check



# =========================================================================
# -------------------------------------------------------------------------
# ************************** SessionDataManager *************************
# -------------------------------------------------------------------------
# =========================================================================

class SessionDataManager:
    """
    Data manager class.
    Data manager controls all the db services and the fetching of the required data
    and storing them in the right format

    A session is the data created by the student and the AI-actor when doing scene. This
    includes the evaluation and correction data. As such
    a session is always connected to an adventure/scene/student.
    A datamanager:
    Knows HOW to retrieve adventure/scene/session/student information
    Knows HOW to store adventure/scene/session/student data
    Knows HOW to update adventure/scene/session/student data
    Knows HOW to delete adventure/scene/session/student data
    """

    def __init__(self):
        pass

    # =========================================================================
    # All method  definitions related to session management
    # =========================================================================

    @staticmethod
    def get_session_data_by_id(session_id:int) -> tuple[dict|None, str]:
        """
         returns a session object with the provided session_id or none if the session_id is not found.
         :param session_id:
         :return:
         """

        if not SessionDataManager.session_exists(session_id):
            return None, f"Session with id : {session_id} does not exist!"
        stmt = db.select(Session).where(
            Session.session_id == session_id)

        session = db.session.execute(stmt).scalars().one()
        a_session = session.serialize()
        messages, result = MessageDataManager.get_all_messages(session_id)
        if result != "OK":
            a_session["messages"] = []
        else:
            a_session["messages"] = messages
        return a_session, result


    @staticmethod
    def session_exists(session_id:int) -> bool:
        """
        Checks if the received session_id represents a session  in the database, i.e. the session table
        :param session_id:

        :return: boolean -> True if the session exists, False otherwise
        """

        stmt = db.select(Session).where(Session.session_id == session_id)
        existing_session = db.session.execute(stmt).scalars().all()

        if len(existing_session) == 1:
            return True
        return False


    @staticmethod
    def store_session_data(adventure_id:int, scene_id:int, student_id:int, session_data:State)->tuple[None|Session, str]:
        """
        Stores the session received data and per message in the session data the following data is stored:
        - human message
        - the AI answer
        - the AI correction
        :param adventure_id:
        :param scene_id:
        :param student_id:
        :param session_data:
        :return:
        """
        field_list = [
            ("messages", list),
            ("corrections", list),
            ("session_evaluation", dict),
            ("goal_achieved", bool),
        ]
        result, message = field_check(session_data, field_list)
        if not result:
            return None, f"Missing field in session_data. The field {message} is missing."

        goal_achieved = session_data.get("goal_achieved", False)
        max_cycle_achieved = session_data.get("max_cycle_achieved", False)
        student_message = []
        persona_message = []
        correction = []
        if len(session_data["messages"]) == 0 or len(session_data["corrections"]) == 0:
            return None, f"Messages are not present in session_data "
        if len(session_data["messages"]) != len(session_data["corrections"]):
            return None, (f"There are not the same amount of messages {len(session_data["messages"])} "
                          f"as there are corrections {len(session_data["corrections"])}")
        for index in range(1, len(session_data["messages"])):
            if index % 2 == 1:
                if session_data["messages"][index].type == "human":
                    print(session_data["messages"][index].content)
                    student_message.append(session_data["messages"][index].content)
                else:
                    print("Data inconsistency! Check state content")
                    return None, "Can not store session due to data inconsistency! A human message was expected, not an AI message. Check state content"
            else:
                if session_data["messages"][index].type == "ai":
                    persona_message.append(session_data["messages"][index].content)
                    print(session_data["messages"][index].content)

                else:
                    print("Can not store session due to data inconsistency! Check state content")
                    return None, "Can not store session due to data inconsistency. An AI message was expected, not a human message. Check state content"
                if session_data["corrections"][index].type == "ai":
                    correction.append(session_data["corrections"][index].content)
                    print(session_data["corrections"][index].content)
                else:
                    print("Can not store session due to data inconsistency! An AI message was expected, not a human message. Check state content")
                    return None, "Can not store session due to data inconsistency! An AI message was expected, not a human message. Check state content"
        if not correction or not student_message or not persona_message:
            return None, "Can not store session due to data inconsistency"
        session_achievement = session_data.get("session_evaluation").get("session_achievement", "")
        used_words = session_data.get("session_evaluation").get("used_words", "")
        used_phrases = session_data.get("session_evaluation").get("used_phrases", "")
        grammar_tips = session_data.get("session_evaluation").get("grammar_tips", "")
        improve_next = session_data.get("session_evaluation").get("missing_to_next_level", "")
        estimated_CEFR_level = session_data.get("session_evaluation").get("estimated_CEFR_level", "")
        scene_status = "Started"
        sequence_nr = SessionDataManager.get_nr_of_sessions_for_scene(adventure_id, scene_id, student_id)

        if goal_achieved:
            scene_status = "Achieved"
        elif max_cycle_achieved:
            scene_status = "Needs retry"
        try:

            new_session = Session(
                adventure_id = adventure_id,
                scene_id = scene_id,
                student_id = student_id,
                session_achievement = session_achievement,
                scene_status = scene_status,
                sequence_nr = sequence_nr,
                used_words = used_words,
                used_phrases = used_phrases,
                grammar_tips = grammar_tips,
                improve_next = improve_next,
                estimated_CEFR_level = estimated_CEFR_level,
            )
            db.session.add(new_session)
            db.session.flush()
        except SQLAlchemyError as e:
            return None, f"Could not store session data, session evaluation object could not be stored. Reason: {e}"

        session_id=new_session.session_id
        stored_message = MessageDataManager.store_message_data(session_id, student_message, persona_message, correction)
        if not stored_message:
            return None, "Could not store session data: chat messages and corrections could not be stored."
        db.session.commit()
        return new_session, "OK"

    @staticmethod
    def get_session_data(adventure_id:int, student_id:int) -> tuple[dict|None, str]:
        """
        For a given adventure_id and student_id, derive all session data from within the scenes.
        1. find all the scenes
        2. Per scene derive:
            a. general scene data like title, scene_id and goal
            b. for the last_session executed for the scene, derive the session data
            c. merge this session data from step b with the general scene data from step a
            d.
        :param adventure_id:
        :param student_id:
        :return:
        """
        adventure_sessions_data = {
            "scenes": []
        }
        all_scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        if not all_scenes:
            return None, f"No scenes found for this adventure. Reason: {reason}"
        for scene in all_scenes:
            if not scene:
                return None, "No scene found for this adventure"
            scene_data = {}
            if (not "scene_id" in scene or
                not "title" in scene or
                not "goal" in scene):
                return None, "Scene data does not contain required fields"
            scene_data["scene_id"] = scene["scene_id"]
            scene_data["title"] = scene["title"]
            scene_data["goal"] = scene["goal"]

            data_all_sessions = SessionDataManager.get_all_session_data_for_scene(adventure_id, scene["scene_id"], student_id)
            if not data_all_sessions or len(data_all_sessions) == 0:
                return None, "No sessions found for this scene"

            # For each scene, only integrate the data from the last held session
            last_session = data_all_sessions[0]  # the stored scene data refers to last from the student
            if not "session_id" in last_session:
                return None, "Session data is missing a session_id!"
            scene_data = scene_data | last_session
            message_data, reason = SessionDataManager.get_session_data_by_id(last_session["session_id"])
            if message_data is None:
                return None, f"No messages are found for this session {last_session['session_id']}. Reason: {reason}"
            if not "messages" in message_data:
                return None, "No message data found for this session"
            data_messages = message_data["messages"]
            if len(data_messages) == 0:
                return None, "No messages found for this session"
            scene_data["messages"] = []
            for message in data_messages:
                if not "student_message" in message or not "persona_message" in message:
                    return None, "Required message fields are not available in message data"
                new_message = {
                    "student_message": message["student_message"],
                    "persona_message": message["persona_message"],
                    "correction": message["correction"],
                    "source": message["source"],
                    "audio_link": message["audio_link"],
                    "audio_content": message["audio_content"]
                }
                scene_data["messages"].append(new_message)
            adventure_sessions_data["scenes"].append(scene_data)

        return adventure_sessions_data, ""


    @staticmethod
    def get_full_student_adventure_sessions_data(adventure_id: int, student_id)-> tuple[dict|None, str]:
        """
        For an adventure there are 2 types of data:
        1. The data that belongs to the framing of the adventure and underlying scenes. Example:
            - title
            - setting
            - description,
            - objectives
            - story_outline, etc.
        2. The data that belongs to the running of an adventure and underling scenes. This is the
        session data. Session data is available for the individual scenes and for the total adventure
        evaluation.
        Example:
            - messages from the student
            = answers from persona
            - correction
            - scene evaluation
            - full adventure evaluation
        This function gets all data for related to both student_adventure data and session data for this adventure/student, i.e. INCLUDING
        the data framing the adventure/scenes.
        :param adventure_id:
        :param student_id:
        :return:
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return None, "Student_Adventure does not exist"

        student_adventure, reason = AdventureDataManager.get_full_student_adventure_data(adventure_id, student_id)
        if student_adventure is None:
            return None, "Student_Adventure evaluation data does not exist"

        if not len(student_adventure) != 0:
            return None, "There should be only 1 Student_Adventure entry for this"
        # move the evaluation data within the student_adventure db within field "evaluations"
        # but first, check if the required fields are present
        field_list = [
            ("adventure_achievement", str),
            ("estimated_CEFR_level", str),
            ("adventure_completed", bool),
            ("strengths", str),
            ("areas_to_improve", str),
            ("practice_tips", str),
            ("missing_to_next_level", str),
            ("title", str),
            ("description", str),
            ("image_url", str),
            ("total_scenes", int),
            ("completed_scenes", int)
        ]

        # "adventure": {
        #     "id": 7,
        #     "title": "A Weekend in Rome",
        #     "description": "Practice Italian in everyday situations.",
        #     "image_url": null,
        #     "completed": true,
        #     "completed_at": "2026-11-22T09:15:00Z",
        #     "total_scenes": 3,
        #     "completed_scenes": 3
        # },
        result, reason = field_check(student_adventure, field_list)
        if not result:
            return None, f"Student_Adventure evaluation data does not contain required data fields. {reason}"
        student_adventure["adventure"] = {}
        if student_adventure["adventure_completed"]:
            student_adventure["adventure"]["goal_achieved"] = "completed"
        else:
            student_adventure["adventure"]["goal_achieved"] = "ongoing"

        student_adventure["adventure"]["completed"] = student_adventure["adventure_completed"]
        student_adventure["adventure"]["description"] = student_adventure["description"]
        student_adventure["adventure"]["image_url"] = student_adventure["image_url"]
        student_adventure["adventure"]["title"] = student_adventure["title"]
        student_adventure["adventure"]["completed_scenes"] = student_adventure["completed_scenes"]
        student_adventure["adventure"]["total_scenes"] = student_adventure["total_scenes"]
        student_adventure["adventure"]["completed_at"] = None

        student_adventure["evaluation"] = {
            "summary" : student_adventure["adventure_achievement"],
            "estimated_CEFR_level" : student_adventure["estimated_CEFR_level"],
            "strengths" : student_adventure["strengths"],
            "areas_to_improve" : student_adventure["areas_to_improve"],
            "practice_tips" : student_adventure["practice_tips"],
            "missing_to_next_level" : student_adventure["missing_to_next_level"],
        }

        sessions_data, result = SessionDataManager.get_session_data(adventure_id, student_id)

        if sessions_data is None:
            student_adventure["session_data"] = {}
            # There is no dynamic session data yet. Create the mandatory elements and return it.

            return student_adventure, f"No sessions found for this adventure. {result}"

        student_adventure["session_data"] = sessions_data

        return student_adventure, "Ok"

    @staticmethod
    def field_check(field) -> tuple[list[str] | None, str]:
        if isinstance(field, str):
            return field.split(';'), "OK"
        if field is None:
            return [], "Field is none"
        return None, "Can't evaluate the adventure session. There are issues with the field."


    @staticmethod
    def get_all_session_data_for_scene(adventure_id:int, scene_id:int, student_id:int) -> None | list[dict]:
        """
        For a specific adventure and student get all stored session data (without messages)
         :param student_id:
         :param adventure_id:
         :param scene_id:

         :return: boolean -> True if the session exists, False otherwise
         """

        stmt = (db.select(Session)
                # .join(Scene, Scene.scene_id == Session.scene_id)
                .where(and_(Session.adventure_id == adventure_id,
                       Session.student_id == student_id,
                            Session.scene_id == scene_id
                            ))).order_by(Session.sequence_nr.desc())
        all_sessions = db.session.execute(stmt).scalars().all()
        all_session_data = [session.serialize() for session in all_sessions]
        if len(all_sessions) < 1:
            return None
        return all_session_data


    @staticmethod
    def get_nr_of_sessions_for_scene(adventure_id: int, scene_id:int, student_id:int) -> int:
        """
        Derive the number of scenes that exists for a specific adventure.
        :param adventure_id:
        :param scene_id:
        :param student_id:
        :return:
       @staticmethod
    def get_all_adventure_session_data_of_student(adventure_id: int, scene_id: int) -> list[dict] | None:
        return SessionDataManager.get_all_adventure_session_data_of_student(adventure_id, scene_id)   """

        if not AdventureDataManager.adventure_exists(adventure_id):
            return -1

        if not StudentDataManager.student_exists(student_id):
            return -1

        if not AdventureDataManager.scene_exists(adventure_id, scene_id):
            return -1

        stmt = db.select(Session).where(and_(Session.adventure_id == adventure_id, Session.scene_id == scene_id, Session.student_id == student_id))
        sessions = db.session.execute(stmt).all()
        return len(sessions)


    @staticmethod
    def get_sessions_data(student_id: int) -> tuple[list | None, str]:
        """
        Fetch all the sessions the student has stored under the student_id in the session table
        :param student_id:
        :return:
        """

        try:
            stmt = db.select(Session).where(Session.student_id == student_id).order_by(Session.sequence_nr.desc())
            all_student_sessions = db.session.execute(stmt).scalars().all()
        except Exception as e:
            return None, f"Could not fetch the sessions from the session table for student {student_id}. Reason : {str(e)}"

        return all_student_sessions, "OK"


    @staticmethod
    def delete_session_data(session_id: int, commitment:bool=True) -> tuple[dict | None, str]:
        """
        Delete the session from the session table and delete the related messages to this session
        from the messages table.
        Algorithm:
        1. Delete the messages that belong to this session_id, no commit
        2. fetch the session to be deleted using the session_id and delete it, no commit
        3. If requested via parameter 'commitment' commit the whole transaction,
        :param commitment: In case the caller of this function wants to postpone the commitment and do the commitment
                           at a later point in time.
        :param session_id:
        :return:
        """
        # 1. Fetch the session to be deleted
        try:
            #1. Delete the message belong to the received session_id
            deleted_messages, reason = MessageDataManager.delete_messages_data(session_id, False)
            if deleted_messages is None:
                return None, f"Could not delete all the messages from session {session_id}. Reason: {reason}"

            #2. Delete the session
            stmt = db.select(Session).where(Session.session_id == session_id)
            session_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if session_to_delete is None:
                return None, f"No Student found with the provided Student ID: {session_to_delete}"
            db.session.delete(session_to_delete)
            db.session.flush()

        except SQLAlchemyError as e:
            db.session.rollback()
            return None, f"Could not fetch the session to be deleted due to {e}"


        if commitment:
            try:
                db.session.commit()
            except SQLAlchemyError as e:
                return None, f"Could not commit the deletion of the session and it's messages. Reason: {e}"
        return session_to_delete, "OK"


# ========================================================================
# ------------------------------------------------------------------------
# ************************** MessageDataManager *************************
# ------------------------------------------------------------------------
# ========================================================================
class MessageDataManager:

    def __init__(self):
        pass

    @staticmethod
    def message_exists(message_id:int) -> bool:
        """
        Checks if the received message_id represents a session  in the database, i.e. the message table
        :param message_id:

        :return: boolean -> True if the session exists, False otherwise
        """

        stmt = db.select(Message).where(Message.message_id == message_id)
        existing_message = db.session.execute(stmt).scalars().all()

        if len(existing_message) == 1:
            return True
        return False


    @staticmethod
    def store_message_data(session_id:int, student_message:list[str], persona_message:list[str], correction:list[str]):
        """
        Store the messages exchanged between the student and the persona, together with the correction of the student message
        in the Messages table
        :param session_id:
        :param student_message:
        :param persona_message:
        :param correction:
        :return:
        """
        if len(student_message) == 0:
            return None
        if len(student_message) != len(persona_message) or len(student_message) != len(correction):
            return None
        message_sequence_nr = 0
        message = None
        for index in range(0, len(student_message)):
            message = Message(
                session_id = session_id,
                student_message = student_message[index],
                persona_message = persona_message[index],
                sequence_nr=message_sequence_nr,
                correction = correction[index],
                source = "text",
                audio_link = "no link. function not working yet",
                audio_content="Not working yet"
            )
            message_sequence_nr += 1
            db.session.add(message)
            db.session.flush()
        return message

    @staticmethod
    def get_all_messages(session_id:int)-> tuple[list[dict|None], str]:
        """
        return all the messages available for the provided session_id
        :param session_id:
        :return:
        """
        try:
            stmt = db.select(Message).where(
                Message.session_id == session_id)
            messages = db.session.execute(stmt).scalars().all()
            if len(messages) < 1:
                return [], "OK"
            return [message.serialize() for message in messages], "OK"
        except OperationalError as e:
            return [], f"An operation error occurred while fetching messages. Reason: {e}"

    @staticmethod
    def delete_messages_data(session_id, commitment:bool=True) -> tuple[dict|None, str]:
        """
        Delete all the messages available for the provided session_id. Only perform the
        commitment when required by parameter commitment
        :param session_id:
        :param commitment:
        :return:
        """
        try:
            stmt = db.select(Message).where(Message.session_id == session_id)
            messages_to_delete = db.session.execute(stmt).scalars().all()
            for message in messages_to_delete:
                db.session.delete(message)
                db.session.flush()
            if commitment:
                db.session.commit()
        except OperationalError as e:
            logging.error(
                f"Fatal error while deleting adventure {session_id} from database. Reason: {e}")
            db.session.rollback()
            return None, f"Fatal error while deleting adventure {session_id} from database. Reason: {e}"
        return messages_to_delete, "OK"

# ========================================================================
# ------------------------------------------------------------------------
# ************************** FeedbackDataManager *************************
# ------------------------------------------------------------------------
# ========================================================================

class FeedbackDataManager:
    """
    Data manager class.
    Data manager controls all the db services and the fetching of the required data
    and storing them in the right format

    Knows HOW to retrieve adventure/scene/session/student information
    Knows HOW to store adventure/scene/session/student data
    Knows HOW to update adventure/scene/session/student data
    Knows HOW to delete adventure/scene/session/student data
    """

    def __init__(self):
        pass

    # =========================================================================
    # All method definitions related to feedback management
    # =========================================================================
