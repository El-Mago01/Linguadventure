"""
This module contains the handling of adventure and Student data which is modeled in model-module.
It creates an abstraction layer for the app-module by providing an interface tailored for
the storage of the data or fetching of adventure related data externally by adventure_data_fetcher-module
The service requests will come from the app-module. The data_manager takes of the fulfillment
of these requests by using the partners models and adventure_data_fetcher.
"""

import logging
import os
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError

from site_landing.data_manager import StudentDataManager
from src.site_landing.data_manager import StudentDataManager as sdm
from sqlalchemy import and_
from src.adventures.helper_functions import save_as_image
from src.support_functions import calculate_progress_percent

from src.models import db, Adventure, Student, Student_Adventure, Persona, Scene

# =========================================================================
# -------------------------------------------------------------------------
# ************************** AdventureDataManager *************************
# -------------------------------------------------------------------------
# =========================================================================

class AdventureDataManager:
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
    # All class definitions related to adventure management
    # =========================================================================

    @staticmethod
    def create_adventure(adventure: dict, creator:str) -> tuple[Adventure|None, str]:
        """
        The received adventure needs to be split apart and then stored in the various databases.

        :param : adventure, a dict which includes the adventure and scene details
        :return: 
        """

        if len(adventure) == 0:
            return None, "Error: Invalid adventure details"

        try:
            if adventure.get("image_url", ""):
                saved_image_link = save_as_image(adventure.get("image_url", ""), "Adventures")
            else:
                saved_image_link = ""
            new_adventure = Adventure(
                title = adventure.get("title",""),
                creator = creator,
                language = adventure.get("language",""),
                level = adventure.get("level",""),
                setting = adventure.get("setting",""),
                description = adventure.get("description", ""),
                intro = adventure.get("intro", ""),
                objectives = adventure.get("objectives",""),
                story_outline = adventure.get("storyOutline",""),
                cliff_hanger = adventure.get("cliffhanger",""),
                image_url = saved_image_link,
                is_active = adventure.get("is_active", False)
            )

            db.session.add(new_adventure)

        # db.session.flush sends the INSERT to the database so movie.movie_id is generated,
        # but the transaction is not permanently committed yet. Commitment follows at
        # db.session.commit
            db.session.flush()
        except (ValueError, OperationalError) as e:
            return None, str(e)
        if not new_adventure.adventure_id:
            return None, "Adventure ID not generated"
        count = 0
        for scene in adventure.get("scenes", []):
            if not scene.get("persona_id", ""):
                return (None,
                    f"Persona ID not provided for scene {count+1} with title: {scene.get('title', 'no title provided')}")
            if not scene.get("title", ""):
                return (None,
                    f"No title provided for scene {count+1}")
            if not scene.get("steps",""):
                return (None,
                        f"No steps provided for scene {count+1}")
            new_scene = Scene(
                adventure_id = new_adventure.adventure_id,
                title = scene.get("title","no title provided"),
                persona_id = scene.get("persona_id", ""),
                scene_order_nr = count+1,
                situation = scene.get("situation", ""),
                goal = scene.get("goal", ""),
                steps = scene.get("steps", ""),
                location = scene.get("location", ""),
                intro = scene.get("intro", ""),
                vocabulary = scene.get("vocabulary", ""),
                grammar = scene.get("grammar", ""),
                must = scene.get("must", ""),
                must_not = scene.get("mustNot", ""),
                exit =scene.get("exit", ""),
                ending = scene.get("ending", ""),
            )
            count += 1
            db.session.add(new_scene)
            db.session.flush()

        db.session.commit()
        return (
            new_adventure, f"Adventure {new_adventure.adventure_id}: {new_adventure.title} created successfully!",)


    @staticmethod
    def get_all_adventures(target_language=None, sorting_command=None) -> list[dict]  |None:
        """
        Interface function for searching for adventures with a specific title within the imdb web-site.
        The search is actually performed by the adventure_data_fetcher module.
        :param target_language:
        :param sorting_command: Indicates how to sort. On what field, and asc or desc.
        :return:
        """

        if sorting_command is None:
            sorting_command = {"sort_by": "title", "direction": "asc"}

        sort_by = sorting_command.get("sort_by", "title")
        direction = sorting_command.get("direction", "asc")
        if target_language is None:
            stmt = db.select(Adventure)
        else:
            stmt = db.select(Adventure).where(Adventure.language==target_language)
        if sort_by == "title":
            if direction == "asc":
                stmt = stmt.order_by(Adventure.title.asc())
            else:
                stmt = stmt.order_by(Adventure.title.desc())
        else:
            if direction == "asc":
                stmt = stmt.order_by(Adventure.creator.asc())
            else:
                stmt = stmt.order_by(Adventure.creator.desc())

        all_adventures = db.session.execute(stmt).scalars().all()
        all_serialized_adventures = [adventure.serialize() for adventure in all_adventures]
        all_adventures = []
        for a_serialized_adventure in all_serialized_adventures:
            stmt = db.select(Scene).join(Adventure, Adventure.adventure_id == a_serialized_adventure.get("adventure_id",-1))
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return None
            a_serialized_adventure["scenes"] = [scene.serialize() for scene in scenes if scene.adventure_id == a_serialized_adventure.get("adventure_id",-1)]
            all_adventures.append(a_serialized_adventure)
        return all_adventures


    @staticmethod
    def get_all_student_adventures(student_id: int, sorting_command: dict|None=None) -> tuple[list[dict] | None, str]:
        """
        returns a list of all adventures for the active Student
        :return:
        """
        if sorting_command is None:
            sorting_command = {"sort_by": "title", "direction": "asc"}

        sort_by = sorting_command.get("sort_by", "title")
        direction = sorting_command.get("direction", "asc")

        stmt = (db.select(Adventure, Student_Adventure)
                .join(Student_Adventure, Student_Adventure.adventure_id==Adventure.adventure_id)
                .where(Student_Adventure.student_id==student_id))
        if sort_by == "title":
            if direction == "asc":
                stmt = stmt.order_by(Adventure.title.asc())
            else:
                stmt = stmt.order_by(Adventure.title.desc())
        else:
            if direction == "asc":
                stmt = stmt.order_by(Adventure.creator.asc())
            else:
                stmt = stmt.order_by(Adventure.creator.desc())

        all_adventures = db.session.execute(stmt).all()

        # serializing the data of the 2 tables combined:
        # One important consideration: duplicate keys
        # When both dictionaries contain the same key, the value from the last dictionary takes precedence.
        # i.e. in this case student_adventure
        all_serialized_adventures  = [
            {
                **adventure.serialize(), # the ** is for dictionary unpacking
                **student_adventure.serialize()
            }
            for adventure, student_adventure in all_adventures
        ]
        all_adventures = []
        for a_serialized_adventure in all_serialized_adventures:
            stmt = db.select(Scene).join(Adventure,
                Adventure.adventure_id == Scene.adventure_id).where(Adventure.adventure_id == a_serialized_adventure.get("adventure_id", -1))
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return None, "No scenes found for this adventure. An adventure must have at least 1 scene"
            a_serialized_adventure["scenes"] = [scene.serialize() for scene in scenes]
            all_adventures.append(a_serialized_adventure)
        if len(all_adventures) == 0:
            return all_adventures, "No adventures stored in database."
        return all_adventures, "OK"

    @staticmethod
    def get_all_adventures_for_student(student_id: int, sorting_command: dict|None=None) -> list[dict] | None:
        """
        Returns a list of all adventures for the student matching the student_id that matches the target language the student
        wants to learn
        :return:
        """
        if sorting_command is None:
            sorting_command = {"sort_by": "title", "direction": "asc"}

        sort_by = sorting_command.get("sort_by", "title")
        direction = sorting_command.get("direction", "asc")

        language, reason = StudentDataManager.get_student_language(student_id)
        if language is None:
            return None
        stmt = (db.select(Adventure, Student_Adventure)
                .join(Student_Adventure, Student_Adventure.adventure_id==Adventure.adventure_id)
                .where(
                    and_(
                        Student_Adventure.student_id==student_id,
                        Adventure.language==language
                    )
                )
        )
        if sort_by == "title":
            if direction == "asc":
                stmt = stmt.order_by(Adventure.title.asc())
            else:
                stmt = stmt.order_by(Adventure.title.desc())
        else:
            if direction == "asc":
                stmt = stmt.order_by(Adventure.creator.asc())
            else:
                stmt = stmt.order_by(Adventure.creator.desc())

        all_adventures = db.session.execute(stmt).scalars().all()
        all_serialized_adventures = [adventure.serialize() for adventure in all_adventures if adventure.is_active]
        all_adventures = []
        for a_serialized_adventure in all_serialized_adventures:
            stmt = db.select(Scene).join(Adventure,
                Adventure.adventure_id == Scene.adventure_id).where(Adventure.adventure_id == a_serialized_adventure.get("adventure_id", -1))
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return None
            a_serialized_adventure["scenes"] = [scene.serialize() for scene in scenes]
            all_adventures.append(a_serialized_adventure)
        return all_adventures


    @staticmethod
    def get_adventure(adventure_id: int) -> dict | None:
        """
        returns an adventure object with the provided adventure_id or none if the adventure_id is not found.
        :param adventure_id:
        :return:
        """

        if not AdventureDataManager.adventure_exists(adventure_id):
            return None
        stmt = db.select(Adventure).where(
            Adventure.adventure_id == adventure_id)
        adventure = db.session.execute(stmt).scalars().one()
        an_adventure = adventure.serialize()
        an_adventure["scenes"], reason = AdventureDataManager.get_all_scenes(adventure_id)
        return an_adventure


    @staticmethod
    def adventure_exists(adventure_id: int) -> bool:
        """
        Checks if the received adventure_id exists in the database
        :param adventure_id: 

        :return: boolean -> True if the adventure exists, False otherwise
        """

        stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
        existing_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_adventures) == 1:
            return True
        return False


    @staticmethod
    def update_adventure(adventure_id: int, updated_adventure_data:dict) -> Adventure | None:
        """
        Update the user_name of the User object that has the provided user_id
        :param adventure_id:
        :param updated_adventure_data:
        :return:
        """

        try:
            adventure_id = int(adventure_id)
        except ValueError:
            return None

        if not AdventureDataManager.adventure_exists(adventure_id):
            return None
        stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
        adventure_to_update = db.session.execute(stmt).scalars().one()
        if adventure_to_update is None:
            return None
        if updated_adventure_data.get("image_url", ""):
            saved_image_link = save_as_image(updated_adventure_data.get("image_url", ""), "Adventures")
        else:
            saved_image_link = ""
        adventure_to_update.title = updated_adventure_data.get("title",adventure_to_update.title)
        adventure_to_update.creator = updated_adventure_data.get("creator", adventure_to_update.creator)
        adventure_to_update.language = updated_adventure_data.get("language", adventure_to_update.language)
        adventure_to_update.minutes = updated_adventure_data.get("minutes", adventure_to_update.minutes)
        adventure_to_update.description = updated_adventure_data.get("description", adventure_to_update.description)
        adventure_to_update.intro = updated_adventure_data.get("intro", adventure_to_update.intro)
        adventure_to_update.objectives = updated_adventure_data.get("objectives", adventure_to_update.objectives)
        adventure_to_update.story_outline = updated_adventure_data.get("storyOutline", adventure_to_update.story_outline)
        adventure_to_update.cliff_hanger = updated_adventure_data.get("cliffhanger", adventure_to_update.cliff_hanger)
        if saved_image_link: # By default, the FE uses an empty image. Not already filled. This might overwrite this image.
            adventure_to_update.image_url = saved_image_link # If the image is not empty, then you can overwrite the link

        updated_scene_data = updated_adventure_data['scenes']
        # adventure_to_update.scenes = []
        if len(updated_scene_data) != len(updated_scene_data):
            return None
        index=0
        for scene in updated_adventure_data.get("scenes", []):
            scene_to_update = AdventureDataManager.get_scene_by_id(scene.get("scene_id", -1))
            if scene_to_update is None:
                return None
            scene_to_update.scene_order_nr = updated_scene_data[index].get("scene_order_nr", -1)
            scene_to_update.title = updated_scene_data[index].get("title", "no title")
            scene_to_update.goal = updated_scene_data[index].get("goal", "no goal defined")
            scene_to_update.situation = updated_scene_data[index].get("situation", "-")
            scene_to_update.steps = updated_scene_data[index].get("steps", "-")
            scene_to_update.location = updated_scene_data[index].get("location", "-")
            scene_to_update.intro = updated_scene_data[index].get("into", "-")
            scene_to_update.vocabulary = updated_scene_data[index].get("vocabulary", "-")
            scene_to_update.grammar = updated_scene_data[index].get("grammar", "-")
            scene_to_update.must = updated_scene_data[index].get("must", "-")
            scene_to_update.must_not = updated_scene_data[index].get("must_not", "-")
            scene_to_update.exit = updated_scene_data[index].get("exit", "-")
            scene_to_update.ending = updated_scene_data[index].get("ending", "-")
            db.session.commit()
            index += 1
        return adventure_to_update


    @staticmethod
    def act_deact_adventure(adventure_id: int, act_deact: bool) -> bool:
        """
        Activates or deactivates the adventure indicated via the adventure_id

        :param adventure_id: adventure identifier
        :param act_deact: boolean -> True if the adventure should be activated, False otherwise
        :return: The Adventure object fitting the adventure_id or None if the adventure does not exist in the DB
        """


        stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
        selected_adventure = db.session.execute(stmt).scalars().one_or_none()

        if not selected_adventure:
            return False
        selected_adventure.is_active = act_deact
        db.session.commit()
        return False


    @staticmethod
    def delete_adventure(adventure_id: int, commit: bool = True) -> Adventure | None:
        """
        Deletes the adventure from the adventure table

        :param adventure_id: adventure identifier
        :param commit: An indicator if the commit should be given or if the commit will be
                       done outside of this function

        :return: The Adventure object fitting the adventure_id or None if the adventure does not exist in the DB
        """

        if not AdventureDataManager.adventure_exists(adventure_id):
            return None
        try:
            stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
            adventure_to_delete = db.session.execute(stmt).scalars().one_or_none()
            db.session.delete(adventure_to_delete)
            db.session.flush()
            if adventure_to_delete is None:
                return None

            stmt = db.select(Scene).where(Scene.adventure_id == adventure_id)
            scenes_to_delete = db.session.execute(stmt).scalars().all()
            for scene_to_delete in scenes_to_delete:
                db.session.delete(scene_to_delete)
                db.session.flush()
            if commit:
                db.session.commit()
        except OperationalError:
            logging.error(
                f"Fatal error while deleting adventure {adventure_id} from database")
            db.session.rollback()
            return None
        image_to_delete = adventure_to_delete.image_url
        if image_to_delete:
            try:
                os.remove(image_to_delete)
            except FileNotFoundError:
                logging.error(f"Image {image_to_delete} not found")

        return adventure_to_delete


    @staticmethod
    def reserve_adventure(adventure_id: int, student_id: int) -> tuple[None, str] | tuple[
        list[dict[Any, Any] | Student_Adventure], str] | tuple[list[dict[Any, Any]], str]:
        """
        Reserves an adventure for a student and returns the student adventure object
        The scene_status that is stored in the student_adventure object has the following codification:
        Each character in the scene_status represents if a scene is locked played by a student together
        with the status of that scene ("achieved", "started" "blocked").
        '0' indicates that the scene is blocked,
        '1' indicates that the scene is available / unblocked
        '2' indicates that the scene was already played by the student and he/she achieved the goal.

        E.g. scene_status = "2100" means:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked

        The initial code for a 4-scene adventure is : "1000
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        adventure = AdventureDataManager.get_adventure(adventure_id)
        if adventure is None:
            return None, f"Adventure with id {adventure_id} is not found"
        if not adventure.get("is_active", False):
            return None, "Adventure is not active"

        if not sdm.student_is_active(student_id):
            return None, "Student is not active"

        student_language, reason = sdm.get_student_language(student_id)
        if student_language is None:
            return None, f"Student did not set a language to learn in the profile. Reason: {reason}"

        if adventure.get("language") != student_language:
            return None, f"The language of the adventure does not match the language the student wants to learn. Reason: {reason}"

        # check if the student has already reserved this adventure
        if AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
            if student_adventure is None:
                return None, f"Student adventure does not exist. Reason {reason}"
            return [student_adventure], "Student has already reserved this adventure"

        nr_of_scenes=AdventureDataManager.get_number_of_scenes(adventure_id)
        status_code = "1"
        for i in range(1, nr_of_scenes):
            status_code += "0"

        new_student_adventure = Student_Adventure(
            adventure_id=adventure_id,
            student_id=student_id,
            current_scene_id=None,  # No current_scene selected yet
            status_code=status_code,
            adventure_achievement = "",
            estimated_CEFR_level="Not measured",
            strengths="",
            areas_to_improve="",
            practice_tips="",
            status="Not started",
            progress_percent=0.0,
            total_scenes=nr_of_scenes,
            completed_scenes=0,
            adventure_completed=False,
        )
        try:
            db.session.add(new_student_adventure)
            db.session.commit()
        except (OperationalError, IntegrityError) as e:
            return None, f"New student_adventure could not be stored in table. Reason: {e}"
        new_student_adventure = new_student_adventure.serialize()
        return [new_student_adventure], "Storage successful!"


    @staticmethod
    def get_scene_status(adventure_id:int, student_id:int, scene_id:int)->tuple[bool, str]:
        """
        Fetch and analyze the status_code for a specific scene_id for a specific adventure/student_id
        E.g. status_code = "2100" means:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked
        if is_scene_unlocked is requested for
        :param adventure_id:
        :param scene_id:
        :param student_id:
        :return:
        """
        adventure = AdventureDataManager.get_adventure(adventure_id)
        if adventure is None:
            return False, "No adventure found"
        if not adventure.get("is_active", False):
            return False, "Adventure is not active"
        if not sdm.student_is_active(student_id):
            return False, "Student is not active"

        # check if the student has already reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "Adventure not yet reserved for this student"
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
        if not student_adventure:
            return False, f"Adventure reserved for this student, but was not found in the database. Reason : {reason}"
        if not isinstance(student_adventure, dict):
            return False, f"Could not get the adventure for this student. Reason: wrong type received: {type(student_adventure)}"
        if len(student_adventure) == 0 or not isinstance(student_adventure, dict):
            return False, "student_adventure cannot be empty and in it's list there must be a dict"
        status_code = student_adventure["status_code"]
        scene_to_check = AdventureDataManager.get_scene_by_id(scene_id)
        if scene_to_check is None:
            return False, "Scene not found"
        scene_to_check = scene_to_check.serialize()
        if not "scene_order_nr" in scene_to_check:
            return False, "Scene order number not found"
        scene_order_nr = scene_to_check["scene_order_nr"]
        if not isinstance(status_code, str) or not isinstance(scene_order_nr, int):
            return False, "status_code must be a string"
        status_code_scene = status_code[scene_order_nr-1]
        if status_code_scene == '2':
            return True, "Achieved"
        elif status_code_scene == '1':
            return True, "Ongoing"
        elif status_code_scene == '0':
            return False, "Blocked"

        return False, "WRONGLY STORED STATUS_CODE"


    @staticmethod
    def complete_and_unlock_scene(adventure_id: int, current_scene_id: int, student_id: int) -> tuple[bool|None, str]:
        """
        Update the status code of current and next scene in the list. E.g. if such a request arrives the following
        take place to update the status_code in the student_adventure table:
        1. get the scene details for received adventure_id
        2. get the student_adventure details for the received adventure_id and student_id
        3. using the current_scene_id, identify the current and next scene_index.
        4. Update the status code for the current and next scene_index
        E.g. if current status_code = "2100" and the received current_scene_id indicates the 2nd index :
        "2100" should become "2210". Each index has the following meaning:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked
        if is_scene_unlocked is requested for
        :param adventure_id:
        :param current_scene_id:
        :param student_id:
        :return: bool
        """
        scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        # The scenes are already ordered by the scene_order_nr

        if scenes is None or len(scenes) == 0:
            return None, f"No scenes found. Reason {reason}"

        # check if the student has already been reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return None, "Adventure not yet reserved for this student"
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, True)
        if student_adventure is None:
            return None, f"No adventure registration found for this student. Reason: {reason}"

        if not isinstance(student_adventure, Student_Adventure):
            return None, "Adventure reserved for this student, but was not found in the database"

        #from the student_adventure table, fetch the status_code (the dict located in the first element of the tuple)
        status_code = student_adventure.status_code
        if len(status_code) != len(scenes):
            return None, "There is a mismatch in length between number of scenes and number of status codes"
        # set the status code for this scene to '2' and for a next scene to '1'. I.e. open the next scene.
        for index in range(len(scenes)):
            if not isinstance(scenes[index], dict):
                return None, "Wrongly stored scenes object. A scene within the scenes list must be a dictionary"
            if scenes[index].get("scene_id", -1) == current_scene_id:
                status_code = status_code[:index] + '2' + status_code[index+1:]
                if index < len(scenes) - 1 and status_code[index + 1] == "0":
                    status_code = status_code[:index+1] + '1' + status_code[index+2:]
                student_adventure.status_code = status_code
                student_adventure.completed_scenes = status_code.count("2")
                student_adventure.progress_percent = calculate_progress_percent(status_code)
                available_scene_index = status_code.find("1")
                if available_scene_index >= 0:
                    student_adventure.current_scene_id = scenes[available_scene_index]["scene_id"]
                else:
                    student_adventure.current_scene_id = current_scene_id
                if student_adventure.completed_scenes == len(scenes):
                    student_adventure.status = "completed"
                else:
                    student_adventure.status = "ongoing"
        db.session.commit()
        return True, "Status updated. Next scene unlocked"

    @staticmethod
    def all_scenes_completed(adventure_id: int, student_id:int) -> bool:

        # check if the student has already reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
        if student_adventure is None:
            return False


        if not isinstance(student_adventure, dict):
            return False

        if not student_adventure["status_code"]:
            return False
        status_code =  student_adventure["status_code"]
        if '0' in status_code or '1' in status_code:
            return False
        wanted_status_code = "2" * len(status_code)
        if status_code == wanted_status_code:
            return True
        return False

    @staticmethod
    def scene_is_last(adventure_id: int, scene_id: int) -> tuple[bool,str]:
        """
        Checks if the provided scene is indeed the last scene of this adventure
        Algorithm:
        1. get all the scenes that belong to the adventure, each scene includes an order number
        2. The order number of the last scene is determined by the number of scenes for the adventure.
           I.e. if an adventure has 2 scenes, the order-nr of the last scene must be 2.
        3. For each scene, check if the scene_id matches.
            - if the scene_id matches, check if the order number of that scene matches the number of scenes in the adventure
        :param adventure_id:
        :param scene_id:
        :return:
        """
        scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        # The scenes are already ordered by the scene_order_nr

        if scenes is None or len(scenes) == 0:
            return False, f"No scenes found. Reason: {reason}"
        number_of_scenes = len(scenes)
        for a_scene in scenes:
            if not isinstance(a_scene, dict):
                return False, "Scene is not a dict"
            if not "scene_order_nr" in a_scene or not "scene_id" in a_scene:
                return False, f"No scene - {a_scene} is corrupted as it fails required information, i.e. scene_order_nr and scene_id"
            if a_scene["scene_id"] == scene_id:
                if a_scene["scene_order_nr"] == number_of_scenes:
                    return True, ""

        return False, f"Scene is not the last scene"

    @staticmethod
    def scene_is_unlocked(adventure_id:int, student_id:int, scene_id:int)->bool:
        """
        Checks if the status of the scene for this student is unlocked
                if status_code_scene == '2':
            return True, "Achieved"
        elif status_code_scene == '1':
            return True, "Ongoing"
        elif status_code_scene == '0':
            return False, "Blocked"
        :param adventure_id:
        :param student_id:
        :param scene_id:
        :return:
        """
        scene_status = AdventureDataManager.get_scene_status(adventure_id, student_id, scene_id)
        return scene_status[0]


    @staticmethod
    def get_full_student_adventure_data(adventure_id, student_id) -> tuple[dict | None, str]:
        """

        :param adventure_id:
        :param student_id:
        :return:
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        try:
            stmt = (
                db.select(Student_Adventure, Student, Adventure)
                .select_from(Student_Adventure)
                .join(Student, Student_Adventure.student_id == Student.student_id)
                .join(Adventure, Student_Adventure.adventure_id == Adventure.adventure_id)
                .where(
                    Student_Adventure.adventure_id == adventure_id,
                    Student_Adventure.student_id == student_id,
                )
            )
            full_student_overview = db.session.execute(stmt).all()

        except OperationalError as e:
            return {}, f"Could not fetch the data from the database: See also error description\n {e}"
        student_adventure, student, adventure = full_student_overview[0]

        student_adventure_d = student_adventure.serialize()
        student_d = student.serialize()
        adventure_d = adventure.serialize()
        all_scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        if all_scenes is None or len(all_scenes) == 0:
            return {}, f"No scenes found. Reason: {reason}"
        all_scenes_status = student_adventure_d.get("status_code","")
        if len(all_scenes) != len(all_scenes_status):
            return {}, f"Student adventure data retrieval failed: The number of scenes ({len(all_scenes)})do not match with the length of status {len(all_scenes_status)}"
        for scene in all_scenes:
            # Decide if this scene should be locked or available and if it can be played
            if not isinstance(scene, dict):
                return {}, f"Student adventure data retrieval failed: scene is wrongly stored: for {adventure_id}"
            this_scene_status =  all_scenes_status[0]
            all_scenes_status = all_scenes_status[1:]
            if this_scene_status == "0":
                scene["status"] = "locked"
                scene["can_play"] = False
            elif this_scene_status == "1":
                scene["status"] = "available"
                scene["can_play"] = True
            elif this_scene_status == "2":
                scene["status"] = "completed"
                scene["can_play"] = True
            else:
                return {}, "Student adventure data retrieval failed: Invalid status value"
            # Per scene fetch the persona
            persona_id = scene.get("persona_id", -1)
            persona = PersonaDataManager.get_persona(persona_id)
            if persona:
                scene["persona"] = persona.serialize()
            else:
                scene["persona"] = {}
        adventure_d["scenes"] = all_scenes
        return student_adventure_d | student_d | adventure_d, "Student adventure data retrieval successful"

    @staticmethod
    def store_adventure_evaluation(state, evaluation:dict) -> None | bool:
        """
        Store the received adventure evaluation in the database
        :param state: Student adventure internal state with sessions data
        :param evaluation:evaluation of the adventure
        :return:
        """
        if not isinstance(state["adventure_id"], int):
            return None

        if not AdventureDataManager.adventure_exists(state["adventure_id"]):
            return None
        stmt = db.select(Student_Adventure).where(
            and_(Student_Adventure.adventure_id == state["adventure_id"],
                 Student_Adventure.student_id == state["student_id"])
        )
        student_adventure_to_update = db.session.execute(stmt).scalars().one()
        if student_adventure_to_update is None:
            return None

        student_adventure_to_update.adventure_achievement = evaluation.get("adventure_achievement","")
        student_adventure_to_update.estimated_CEFR_level = evaluation.get("estimated_CEFR_level","")
        student_adventure_to_update.strengths = evaluation.get("strengths", "")
        student_adventure_to_update.phrases_successfully_used = evaluation.get("areas_to_improve", "")
        student_adventure_to_update.practice_tips = evaluation.get("practice_tips", "")
        student_adventure_to_update.areas_to_improve = evaluation.get("areas_to_improve", "")
        student_adventure_to_update.missing_to_next_level = evaluation.get("missing_to_next_level","")
        status_code = student_adventure_to_update.status_code
        student_adventure_to_update.progress_percent = calculate_progress_percent(status_code)
        student_adventure_to_update.total_scenes = len(status_code)
        student_adventure_to_update.completed_scenes = status_code.count("2")
        if state["adventure_completed"]:
            student_adventure_to_update.status = "completed"
        else:
            student_adventure_to_update.status = "ongoing"
        student_adventure_to_update.adventure_completed = state["adventure_completed"]

        db.session.commit()
        return True


    @staticmethod
    def change_adventure_status(adventure_id: int, student_id: int, new_status: str) -> tuple[bool, str]:
        """
        the following status are allowed:
        "Reserved", "
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False, "Status not changed: adventure does not exist"

        if not sdm.student_exists(adventure_id):
            return False, "Status not changed: student does not exist"

        if len(new_status) != AdventureDataManager.get_number_of_scenes(adventure_id):
            return False, "Status not changed, new status setting not allowed."

        for char in new_status:
            if char not in ["0", "1", "2"]:
                return False, "Status not changed, new status setting not allowed."

        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "Status not changed, student_adventure entry does not exist"
        try:
            a_student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
            if a_student_adventure is None:
                return False, f"Status not changed, could not find the specific adventure for this student"
            if not isinstance(a_student_adventure, dict):
                return False, f"Status not changed. Reason: unexpected type received while getting this adventure of the student"
            a_student_adventure["status"] = new_status
            db.session.add(a_student_adventure)
            db.session.commit()
        except OperationalError as e:
            return False, f"Status not change, could not store the Student_Adventure data. Reason: {e}"

        return True, "Status changed"


    @staticmethod
    def student_adventure_exists(adventure_id: int, student_id: int) -> bool:

        """
        Checks if the received adventure_id and student_id exists in the database
        :param adventure_id:
        :param student_id:

        :return: boolean -> True if the adventure exists, False otherwise
        """


        if not AdventureDataManager.adventure_exists(adventure_id):
            return False
        if not sdm.student_exists(student_id):
            return False

        stmt = db.select(Student_Adventure).where(and_(
            Student_Adventure.adventure_id == adventure_id,
            Student_Adventure.student_id == student_id))
        existing_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_adventures) < 1:
            return False
        return True

    @staticmethod
    def get_student_adventure(adventure_id: int, student_id: int, db_obj:bool=False) -> tuple[dict|Student_Adventure|None, str]:
        """
        get the specific student_adventure. As such, if more than 1 student_adventures exist, all found elements will
        be returned. If not found and empty
        :param adventure_id:
        :param student_id:
        :param db_obj: Return of the pure Student_Adventure or a dict.
        :return:
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        stmt = db.select(Student_Adventure).where(and_(
            Student_Adventure.adventure_id == adventure_id), Student_Adventure.student_id == student_id)
        existing_student_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_student_adventures) != 1:
            return None, "This adventure is listed more than once for this student. This should not occur"
        if db_obj:
            return existing_student_adventures[0], "OK"
        try:
            student_adventure = existing_student_adventures[0].serialize()
        except IndexError as e:
            return None, f"Could not create a dictionary for this adventure for the student. See also {e}"

        return student_adventure, "OK"


    @staticmethod
    def delete_student_adventures(student_id:int)-> tuple[list|None, str]:
        """
        Delete all the data related for this student, meaning that calling this function the following
        transaction is made:
        - deletion of all the related adventures the student had reserved in Student_Adventure table
        - deletion of all the sessions per adventure the student has stored in Sessions table
        - deletion of all the messages per sessions.

        As this is quite some stuff to delete and something can go wrong, before commitment of the
        new final state where all of the above entries are deleted, we'll flush first before we
        delete a student_adventure entry.

        Algorithm
        1. get a list with all the reserved student_adventures from the Student_Adventure table
        2. for each student_adventure within the list of student_adventures do the following:
            a. get a list with the available sessions for this student
            b. Per session within the list of available sessions:
                I. delete the session using delete_session_data which in itself delete all the
                    relevant messages for this session. Do not commit yet.
            c. delete this specific student_adventure from the Student_Adventure table
        3. commit the whole transaction.

        :param student_id:
        :return:
        """
        from src.play.data_manager import SessionDataManager as sesdm
        # 1. Get a list with all the reserved student_adventures
        student_adventures, reason = AdventureDataManager.get_all_student_adventures(student_id)
        if student_adventures is None:
            return None, f"Error, could not fetch reserved adventures for this student due to {reason}"

        deleted_student_adventures = []

        # 2. For each student_adventure from the list, get the sessions and delete them.
        for student_adventure in student_adventures:
            #2a. get the sessions for this specific student_adventure reservation
            created_sessions, reason = sesdm.get_sessions_data(student_id)
            if created_sessions is None:
                return None, f"Error, could not fetch sessions for this student due to {reason}"
            # 2b. Per session, delete the available messages and delete this session
            for session in created_sessions:
                session_id = session.session_id
                if session_id is None:
                    return None, f"Error, session is stored without a session_id"
                try:
                    # Call on delete_session_data that deletes the current session together with
                    # all the messages for this session. No commitment for the deletion is made.
                    deleted_session, reason = sesdm.delete_session_data(session_id, False)
                    if deleted_session is None:
                        db.session.rollback()
                        return None, f"Error, failed to delete session {session_id}. Reason: {reason}."
                except OperationalError as e:
                    logging.error(
                        f"Fatal error while deleting session {session_id} from database")
                    db.session.rollback()
                    return None, f"Fatal error while deleting adventure {session_id} from database"

            # Now that all the sessions are deleted
            stmt = db.select(Student_Adventure).where(
                and_(
                    Student_Adventure.student_id == student_id,
            Student_Adventure.adventure_id == student_adventure["adventure_id"]
                )
            )
            student_adventures_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if student_adventures_to_delete is None:
                return None, "Adventure not found"
            db.session.delete(student_adventures_to_delete)
            db.session.flush()
            deleted_student_adventures.append(student_adventures_to_delete)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return None, f"We almost made it. Needed to rollback the deletion of all data stored for this student. Reason: {e}"

        return deleted_student_adventures, "OK"

# =========================================================================
# -------------------------------------------------------------------------
# *************************** SCENE RELATED DATA **************************
# -------------------------------------------------------------------------
# =========================================================================



    # =========================================================================
    # All method definitions related to scenes management
    # =========================================================================

    @staticmethod
    def get_number_of_scenes(adventure_id: int) -> int:
        """
        Derive the number of scenes that exists for a specific adventure.
        :param adventure_id:
        :return:
        """

        stmt = db.select(Scene).join(Adventure, Adventure.adventure_id == Scene.adventure_id).where(Adventure.adventure_id == adventure_id)
        scenes = db.session.execute(stmt).all()
        return len(scenes)

    @staticmethod
    def scene_exists(adventure_id: int, scene_id: int) -> bool:
        """
        Checks if the received combination of adventure_id and scene_id exists in the scene table
        :param scene_id:
        :param adventure_id:

        :return: boolean -> True if the adventure exists, False otherwise
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False

        stmt = (db.select(Scene)
        .where(and_(
            Scene.adventure_id == adventure_id,
            Scene.scene_id == scene_id)))
        existing_scene = db.session.execute(stmt).scalars().all()

        if len(existing_scene) < 1:
            return False
        return True


    @staticmethod
    def set_current_scene(adventure_id:int, student_id:int, current_scene_id: int) -> tuple[bool, str]:
        """
        the following status are allowed:
        "Reserved", "
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False, "Current scene not changed: adventure does not exist"

        if not sdm.student_exists(adventure_id):
            return False, "Current scene not changed: student does not exist"

        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "The adventure is not yet assigned to this student"

        if not AdventureDataManager.scene_exists(adventure_id, current_scene_id):
            return False, "Current scene not changed, new scene does not exist."

        a_student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, True)
        if a_student_adventure is None:
            return False, f"Student not assigned to this adventure. Reason {reason}"
        a_student_adventure.current_scene_id = current_scene_id
        try:
            db.session.add(a_student_adventure)
            db.session.commit()
        except OperationalError as e:
            return False, f"Status not change, could not store the Student_Adventure data. Reason: {e}"

        return True, "current_scene allocated"


    @staticmethod
    def get_all_scenes(adventure_id:int)-> tuple[list[dict|None], str]:
        """
        get all scenes for the provided adventure_id
        :param adventure_id:
        :return:
        """

        try:
            stmt = db.select(Scene).where(
                Scene.adventure_id == adventure_id).order_by(Scene.scene_order_nr)
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return [], f"No scenes found for adventure with id {adventure_id}"
            return [scene.serialize() for scene in scenes], "OK"
        except OperationalError:
            return [], "Operational error encountered"


    @staticmethod
    def get_scene_by_id(scene_id:int)-> Scene | None:
        """
        returns the scene object with the provided scene_id
        :param scene_id:
        :return:
        """

        try:
            stmt = db.select(Scene).where(
                Scene.scene_id == scene_id)
            scene = db.session.execute(stmt).scalars().one()
            if scene is None:
                return None
            return scene
        except OperationalError:
            return None

# =========================================================================
# -------------------------------------------------------------------------
# *************************** PersonaDataManager **************************
# -------------------------------------------------------------------------
# =========================================================================

class PersonaDataManager:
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
        # All class definitions related to persona handling
        # =========================================================================
        @staticmethod
        def get_all_personas(sorting_command=None) -> list[Persona]:
            """
            Interface function for searching for adventures with a specific title within the imdb web-site.
            The search is actually performed by the adventure_data_fetcher module.
            :param sorting_command:
            :return:
            """
            if sorting_command is None:
                sorting_command = {"sort_by": "title", "direction": "asc"}
            sort_by = sorting_command.get("sort_by", "title")
            direction = sorting_command.get("direction", "asc")
            stmt = db.select(Persona)
            if sort_by == "first_name":
                if direction == "asc":
                    stmt = stmt.order_by(Persona.first_name.asc())
                else:
                    stmt = stmt.order_by(Persona.first_name.desc())
            else:
                if direction == "asc":
                    stmt = stmt.order_by(Persona.last_name.asc())
                else:
                    stmt = stmt.order_by(Persona.last_name.desc())
            all_personas = db.session.execute(stmt).scalars().all()
            return all_personas

        @staticmethod
        def get_persona(persona_id: int) -> Persona | None:
            """
            Returns an adventure object with the provided persona_id or none if the persona_id is not found.
            :param persona_id:
            :return:
            """

            if not PersonaDataManager.persona_exists(persona_id):
                return None
            stmt = db.select(Persona).where(
                Persona.persona_id == persona_id)
            persona = db.session.execute(stmt).scalars().one()
            return persona

        @staticmethod
        def create_persona(persona: dict) -> tuple[Persona|None, str]:
            """
            Stores a new persona in the database.

            :param : persona object as dict
            :return: Persona object
            """
            if len(persona) == 0:
                return None, "received persona is empty"

            try:
                if persona.get("photo", ""):
                    saved_image_link = save_as_image(persona.get("photo", ""), "Personas")
                else:
                    saved_image_link = ""
                new_persona = Persona(
                    first_name=persona.get("first_name", ""),
                    last_name=persona.get("last_name", ""),
                    nationality=persona.get("nationality", ""),
                    description=persona.get("description", ""),
                    gender=persona.get("gender", ""),
                    image_url=saved_image_link,
                    age=persona.get("age", ""),
                    role=persona.get("role",""),
                )
                db.session.add(new_persona)
                db.session.flush()
                db.session.commit()
            except (ValueError, OperationalError) as e:
                return None, f"Error: adventure details could not be fetched. Reason: {str(e)}"

            return (
                new_persona, f"persona {new_persona.first_name} {new_persona.last_name} created successfully!",)

        @staticmethod
        def persona_exists(persona_id: int) -> bool:
            """
            Checks if the received persona_id exists in the database
            :param persona_id:

            :return: boolean -> True if the persona exists, False otherwise
            """
            stmt = db.select(Persona).where(Persona.persona_id == persona_id)
            existing_adventures = db.session.execute(stmt).scalars().all()

            if len(existing_adventures) != 0:
                return True
            return False


        @staticmethod
        def update_persona(persona_id: int, updated_persona_data:dict) -> Persona | None:
            """
            Update the user_name of the User object that has the provided user_id
            :param persona_id:
            :param updated_persona_data:
            :return:
            """
            try:
                persona_id = int(persona_id)
            except ValueError:
                return None

            if not PersonaDataManager.persona_exists(persona_id):
                return None
            stmt = db.select(Persona).where(Persona.persona_id == persona_id)
            persona_to_update = db.session.execute(stmt).scalars().all()
            if updated_persona_data.get("photo","") == "" and persona_to_update[0].image_url:
                try:
                    os.remove(persona_to_update[0].image)
                except FileNotFoundError:
                    logging.error(f"Image {persona_to_update[0].image} not found")
            if len(persona_to_update) != 1:
                return None

            if updated_persona_data.get("photo", ""):
                saved_image_link = save_as_image(updated_persona_data.get("photo", ""), "Personas")
            else:
                saved_image_link = ""
            persona_to_update[0].first_name = updated_persona_data.get("first_name",persona_to_update[0].first_name)
            persona_to_update[0].last_name = updated_persona_data.get("last_name",persona_to_update[0].last_name)
            persona_to_update[0].image_url =saved_image_link
            persona_to_update[0].age = updated_persona_data.get("age", persona_to_update[0].age)
            persona_to_update[0].role = updated_persona_data.get("role", persona_to_update[0].role)
            persona_to_update[0].nationality = updated_persona_data.get("nationality", persona_to_update[0].nationality)
            persona_to_update[0].description = updated_persona_data.get("description", persona_to_update[0].description)
            persona_to_update[0].gender = updated_persona_data.get("gender", persona_to_update[0].gender)
            persona_to_update[0].last_name = updated_persona_data.get("last_name", persona_to_update[0].last_name)
            db.session.commit()
            return persona_to_update[0]


        @staticmethod
        def delete_persona(persona_id: int, commit: bool = True) -> Persona | None:
            """
            Deletes the persona from the persona table

            :param persona_id: persona identifier
            :param commit: An indicator if the commit should be given or if the commit will be
                           done outside of this function (i.e. commit = False)

            :return: The Persona object fitting the persona_id or None if the persona does not exist in the DB
            """

            if not PersonaDataManager.persona_exists(persona_id):
                return None
            stmt = db.select(Persona).where(Persona.persona_id == persona_id)
            persona_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if persona_to_delete is None:
                return None
            image_to_delete = persona_to_delete.image_url
            if image_to_delete:
                try:
                    os.remove(image_to_delete)
                except FileNotFoundError:
                    logging.error(f"Image {image_to_delete} not found")
            try:
                db.session.delete(persona_to_delete)
                if commit:
                    db.session.commit()
            except OperationalError:
                logging.error(
                    f"Fatal error while deleting adventure {persona_id} from database")
                db.session.rollback()
                return None

            return persona_to_delete

