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

from flask import current_app
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from site_landing.data_manager import StudentDataManager
from src.site_landing.data_manager import StudentDataManager as sdm
from sqlalchemy import and_
from src.adventures.helper_functions import delete_saved_image, save_as_image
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

    @staticmethod
    def _validate_scene_payloads(scenes: list[dict]) -> tuple[bool, str]:
        if not isinstance(scenes, list) or not scenes:
<<<<<<< HEAD
            return False, "Add at least one scene"
        if len(scenes) > 30:
            return False, "An adventure can contain at most 30 scenes"

        scene_ids = set()
        issues = []
        for index, scene in enumerate(scenes, start=1):
            if not scene.get("persona_id"):
                issues.append(f"Scene {index}: select a persona")
            else:
                try:
                    persona_id = int(scene["persona_id"])
                    if persona_id < 1:
                        raise ValueError
                    if db.session.get(Persona, persona_id) is None:
                        issues.append(
                            f"Scene {index}: the selected persona no longer exists; choose another persona"
                        )
                except (TypeError, ValueError):
                    issues.append(f"Scene {index}: select a valid persona")
            if not str(scene.get("title", "")).strip():
                issues.append(f"Scene {index}: enter a scene title")
            if not str(scene.get("steps", "")).strip():
                issues.append(f"Scene {index}: enter the conversation steps")
=======
            return False, "An adventure must contain at least one scene"

        scene_ids = set()
        for index, scene in enumerate(scenes, start=1):
            if not isinstance(scene, dict):
                return False, f"Scene {index} is not a valid object"
            if not scene.get("persona_id"):
                return False, f"Persona ID not provided for scene {index}"
            try:
                int(scene["persona_id"])
            except (TypeError, ValueError):
                return False, f"Persona ID is invalid for scene {index}"
            if not str(scene.get("title", "")).strip():
                return False, f"No title provided for scene {index}"
            if not str(scene.get("steps", "")).strip():
                return False, f"No steps provided for scene {index}"
>>>>>>> refs/remotes/origin/main

            scene_id = scene.get("scene_id")
            if scene_id not in (None, ""):
                try:
                    scene_id = int(scene_id)
<<<<<<< HEAD
                    if scene_id < 1:
                        raise ValueError
                except (TypeError, ValueError):
                    issues.append(
                        f"Scene {index} has an invalid database ID; reload the editor and try again"
                    )
                else:
                    if scene_id in scene_ids:
                        issues.append(
                            f"Scene {index} repeats scene ID {scene_id}; reload the editor and try again"
                        )
                    scene_ids.add(scene_id)

        if issues:
            return False, "; ".join(issues)

        return True, "OK"

    @staticmethod
    def validate_adventure_payload(
        adventure: dict,
        *,
        require_overview_fields: bool,
    ) -> tuple[bool, str]:
        """Return all corrections an administrator can make before saving."""
        issues = []
        required_fields = (
            ("title", "Adventure title is required"),
            ("language", "Target language is required"),
            ("level", "Target level is required"),
        )
        for field, message in required_fields:
            if require_overview_fields or field in adventure:
                if not str(adventure.get(field, "")).strip():
                    issues.append(message)

        if "minutes" in adventure and adventure["minutes"] not in (None, ""):
            try:
                minutes = int(adventure["minutes"])
                if minutes < 1 or minutes > 120:
                    raise ValueError
            except (TypeError, ValueError):
                issues.append(
                    "Approximate minutes must be between 1 and 120"
                )

        scenes_are_valid, scene_reason = (
            AdventureDataManager._validate_scene_payloads(
                adventure.get("scenes")
            )
        )
        if not scenes_are_valid:
            issues.extend(scene_reason.split("; "))

        image_data = adventure.get("image_url")
        if image_data and not (
            isinstance(image_data, str)
            and image_data.startswith("data:image/jpeg;base64,")
        ):
            issues.append(
                "Adventure poster must be a JPEG image; choose the poster again"
            )

        if issues:
            return (
                False,
                "Please correct the following before saving: "
                + "; ".join(issues)
                + ".",
            )
=======
                except (TypeError, ValueError):
                    return False, f"Scene ID is invalid for scene {index}"
                if scene_id in scene_ids:
                    return False, f"Scene ID {scene_id} occurs more than once"
                scene_ids.add(scene_id)

>>>>>>> refs/remotes/origin/main
        return True, "OK"

    @staticmethod
    def _apply_scene_data(scene: Scene, scene_data: dict, scene_order_nr: int) -> None:
        scene.scene_order_nr = scene_order_nr
        scene.persona_id = int(scene_data["persona_id"])
        scene.title = scene_data.get("title", "")
        scene.situation = scene_data.get("situation", "")
        scene.goal = scene_data.get("goal", "")
        scene.steps = scene_data.get("steps", "")
        scene.location = scene_data.get("location", "")
        scene.intro = scene_data.get("intro", "")
        scene.vocabulary = scene_data.get("vocabulary", "")
        scene.grammar = scene_data.get("grammar", "")
        scene.must = scene_data.get("must", "")
        scene.must_not = scene_data.get(
            "must_not",
            scene_data.get("mustNot", ""),
        )
        scene.exit = scene_data.get("exit", "")
        scene.ending = scene_data.get("ending", "")


    # =========================================================================
    # All class definitions related to adventure management
    # =========================================================================

    @staticmethod
    def create_adventure(
        adventure: dict,
        creator: str,
    ) -> tuple[Adventure | None, str, str | None]:
        """
        The received adventure needs to be split apart and then stored in the various databases.

        :param : adventure, a dict which includes the adventure and scene details
        :return: 
        """

<<<<<<< HEAD
        try:
            payload_is_valid, reason = (
                AdventureDataManager.validate_adventure_payload(
                    adventure,
                    require_overview_fields=True,
                )
            )
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception("Could not validate adventure creation data")
            return (
                None,
                "The adventure could not be validated because the database is unavailable. Try again.",
                "storage",
            )
        if not payload_is_valid:
            db.session.rollback()
            return None, reason, "validation"

        scenes = adventure["scenes"]
=======
        if not isinstance(adventure, dict) or len(adventure) == 0:
            return None, "Error: Invalid adventure details"
>>>>>>> refs/remotes/origin/main

        scenes = adventure.get("scenes", [])
        scenes_are_valid, reason = AdventureDataManager._validate_scene_payloads(scenes)
        if not scenes_are_valid:
            db.session.rollback()
            return None, reason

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
                minutes = adventure.get("minutes"),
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
            if not new_adventure.adventure_id:
<<<<<<< HEAD
                raise RuntimeError("Adventure ID not generated")
=======
                raise ValueError("Adventure ID not generated")
>>>>>>> refs/remotes/origin/main

            for scene_order_nr, scene_data in enumerate(scenes, start=1):
                new_scene = Scene(adventure_id=new_adventure.adventure_id)
                AdventureDataManager._apply_scene_data(
                    new_scene,
                    scene_data,
                    scene_order_nr,
                )
                db.session.add(new_scene)

            db.session.commit()
<<<<<<< HEAD
        except (ValueError, TypeError):
            db.session.rollback()
            return (
                None,
                "The adventure poster could not be read. Choose a valid JPEG image and try again.",
                "validation",
            )
        except (OSError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not create adventure")
            return (
                None,
                "The adventure could not be saved because of a storage error. Try again. If it continues, contact support.",
                "storage",
            )
=======
        except (ValueError, TypeError, SQLAlchemyError) as e:
            db.session.rollback()
            return None, str(e)
>>>>>>> refs/remotes/origin/main

        return (
            new_adventure,
            f"Adventure {new_adventure.adventure_id}: {new_adventure.title} created successfully!",
            None,
        )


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
    def update_adventure(
        adventure_id: int,
        updated_adventure_data: dict,
    ) -> tuple[Adventure | None, str, str | None]:
        """
        Update the user_name of the User object that has the provided user_id
        :param adventure_id:
        :param updated_adventure_data:
        :return:
        """

        try:
            adventure_id = int(adventure_id)
        except (TypeError, ValueError):
<<<<<<< HEAD
            return (
                None,
                "Adventure ID is invalid. Return to Adventure Administration and reopen the adventure.",
                "validation",
            )

        try:
            payload_is_valid, reason = (
                AdventureDataManager.validate_adventure_payload(
                    updated_adventure_data,
                    require_overview_fields=False,
                )
            )
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception("Could not validate adventure update data")
            return (
                None,
                "The adventure could not be validated because the database is unavailable. Try again.",
                "storage",
            )
        if not payload_is_valid:
            db.session.rollback()
            return None, reason, "validation"

        updated_scene_data = updated_adventure_data["scenes"]

        try:
            stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
            adventure_to_update = db.session.execute(stmt).scalars().one_or_none()
            if adventure_to_update is None:
                return (
                    None,
                    f"Adventure {adventure_id} no longer exists. Return to Adventure Administration and reopen it.",
                    "not_found",
                )

            adventure_fields = {
                "title": "title",
                "creator": "creator",
                "language": "language",
                "level": "level",
                "minutes": "minutes",
                "setting": "setting",
                "description": "description",
                "intro": "intro",
                "objectives": "objectives",
                "storyOutline": "story_outline",
                "cliffhanger": "cliff_hanger",
            }
            for payload_field, model_field in adventure_fields.items():
                if payload_field in updated_adventure_data:
                    setattr(
                        adventure_to_update,
                        model_field,
                        updated_adventure_data[payload_field],
                    )

            if "image_url" in updated_adventure_data:
                image_data = updated_adventure_data["image_url"]
                adventure_to_update.image_url = (
                    save_as_image(image_data, "Adventures")
                    if image_data
                    else ""
                )

            existing_scenes = db.session.execute(
                db.select(Scene).where(Scene.adventure_id == adventure_id)
            ).scalars().all()
            existing_scenes_by_id = {
                scene.scene_id: scene for scene in existing_scenes
            }
            retained_scene_ids = set()

            for scene_order_nr, scene_data in enumerate(updated_scene_data, start=1):
                scene_id = scene_data.get("scene_id")
                if scene_id in (None, ""):
                    scene_to_update = Scene(adventure_id=adventure_id)
                    db.session.add(scene_to_update)
                else:
                    scene_id = int(scene_id)
                    scene_to_update = existing_scenes_by_id.get(scene_id)
                    if scene_to_update is None:
                        db.session.rollback()
                        return (
                            None,
                            f"Scene {scene_order_nr} no longer belongs to this adventure. Reload the editor and apply your changes again.",
                            "conflict",
                        )
                    retained_scene_ids.add(scene_id)

                AdventureDataManager._apply_scene_data(
                    scene_to_update,
                    scene_data,
                    scene_order_nr,
                )

            for scene in existing_scenes:
                if scene.scene_id not in retained_scene_ids:
                    db.session.delete(scene)

            db.session.commit()
            return adventure_to_update, "Adventure updated successfully", None
        except (ValueError, TypeError):
            db.session.rollback()
            return (
                None,
                "The adventure contains a value that could not be processed. Review the fields and try again.",
                "validation",
            )
        except (OSError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not update adventure %s", adventure_id)
            return (
                None,
                "The adventure could not be saved because of a storage error. Try again. If it continues, contact support.",
                "storage",
            )
=======
            return None

        if not isinstance(updated_adventure_data, dict):
            return None

        updated_scene_data = updated_adventure_data.get("scenes")
        scenes_are_valid, _ = AdventureDataManager._validate_scene_payloads(
            updated_scene_data
        )
        if not scenes_are_valid:
            db.session.rollback()
            return None

        try:
            stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
            adventure_to_update = db.session.execute(stmt).scalars().one_or_none()
            if adventure_to_update is None:
                return None

            adventure_fields = {
                "title": "title",
                "creator": "creator",
                "language": "language",
                "level": "level",
                "minutes": "minutes",
                "setting": "setting",
                "description": "description",
                "intro": "intro",
                "objectives": "objectives",
                "storyOutline": "story_outline",
                "cliffhanger": "cliff_hanger",
            }
            for payload_field, model_field in adventure_fields.items():
                if payload_field in updated_adventure_data:
                    setattr(
                        adventure_to_update,
                        model_field,
                        updated_adventure_data[payload_field],
                    )

            if "image_url" in updated_adventure_data:
                image_data = updated_adventure_data["image_url"]
                adventure_to_update.image_url = (
                    save_as_image(image_data, "Adventures")
                    if image_data
                    else ""
                )

            existing_scenes = db.session.execute(
                db.select(Scene).where(Scene.adventure_id == adventure_id)
            ).scalars().all()
            existing_scenes_by_id = {
                scene.scene_id: scene for scene in existing_scenes
            }
            retained_scene_ids = set()

            for scene_order_nr, scene_data in enumerate(updated_scene_data, start=1):
                scene_id = scene_data.get("scene_id")
                if scene_id in (None, ""):
                    scene_to_update = Scene(adventure_id=adventure_id)
                    db.session.add(scene_to_update)
                else:
                    scene_id = int(scene_id)
                    scene_to_update = existing_scenes_by_id.get(scene_id)
                    if scene_to_update is None:
                        raise ValueError(
                            f"Scene {scene_id} does not belong to adventure {adventure_id}"
                        )
                    retained_scene_ids.add(scene_id)

                AdventureDataManager._apply_scene_data(
                    scene_to_update,
                    scene_data,
                    scene_order_nr,
                )

            for scene in existing_scenes:
                if scene.scene_id not in retained_scene_ids:
                    db.session.delete(scene)

            db.session.commit()
            return adventure_to_update
        except (ValueError, TypeError, SQLAlchemyError):
            db.session.rollback()
            return None
>>>>>>> refs/remotes/origin/main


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
        scene_status, reason = AdventureDataManager.get_scene_status(adventure_id, student_id, scene_id)
        return scene_status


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
        student_adventure_to_update.strengths = evaluation.get("strengths") or ""
        student_adventure_to_update.practice_tips = evaluation.get("practice_tips") or ""
        student_adventure_to_update.areas_to_improve = evaluation.get("areas_to_improve") or ""
        student_adventure_to_update.missing_to_next_level = evaluation.get("missing_to_next_level") or ""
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

        @staticmethod
        def _validate_persona_payload(persona: dict) -> tuple[dict | None, str]:
            if not isinstance(persona, dict) or not persona:
                return None, "persona must be a non-empty object"

            normalized = dict(persona)
            for field in (
                "first_name",
                "last_name",
                "description",
                "gender",
                "role",
            ):
                value = str(persona.get(field) or "").strip()
                if not value:
                    return None, f"{field} is required"
                normalized[field] = value

            try:
<<<<<<< HEAD
                age = int(persona.get("age", "-1"))
=======
                age = int(persona.get("age"))
>>>>>>> refs/remotes/origin/main
            except (TypeError, ValueError):
                return None, "age must be a whole number between 4 and 130"
            if isinstance(persona.get("age"), bool) or not 4 <= age <= 130:
                return None, "age must be a whole number between 4 and 130"
            normalized["age"] = age
            normalized["nationality"] = str(
                persona.get("nationality") or ""
            ).strip()
            return normalized, "OK"

        @staticmethod
        def _prepare_persona_image(image_data: str | None) -> tuple[str, bool]:
            if not image_data:
                return "", False
            if image_data.startswith("data:image/jpeg;base64,"):
                return save_as_image(image_data, "Personas"), True

            static_url_path = (current_app.static_url_path or "/static").rstrip("/")
            if image_data.startswith(f"{static_url_path}/images/personas/"):
                return image_data, False
            raise ValueError("image_url must be a JPEG upload or a persona image URL")

        @staticmethod
        def _image_is_still_referenced(image_url: str) -> bool:
            if not image_url:
                return False
            reference_count = db.session.scalar(
                db.select(db.func.count())
                .select_from(Persona)
                .where(Persona.image_url == image_url)
            )
            return bool(reference_count)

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
            normalized, reason = PersonaDataManager._validate_persona_payload(persona)
            if normalized is None:
                return None, reason

            saved_image_link = ""
            created_image_file = False
            try:
                image_data = normalized.get(
                    "image_url",
                    normalized.get("photo"),
                )
                saved_image_link, created_image_file = (
                    PersonaDataManager._prepare_persona_image(image_data)
                )
                new_persona = Persona(
                    first_name=normalized["first_name"],
                    last_name=normalized["last_name"],
                    nationality=normalized["nationality"],
                    description=normalized["description"],
                    gender=normalized["gender"],
                    image_url=saved_image_link,
                    age=normalized["age"],
                    role=normalized["role"],
                )
                db.session.add(new_persona)
                db.session.commit()
            except (OSError, RuntimeError, ValueError, SQLAlchemyError) as e:
                db.session.rollback()
                if created_image_file and saved_image_link:
                    try:
                        delete_saved_image(saved_image_link, "Personas")
                    except (OSError, RuntimeError, ValueError):
                        logging.exception("Could not clean up an unused persona image")
                return None, f"Persona could not be created. Reason: {str(e)}"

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
            except (TypeError, ValueError):
                return None

            normalized, _ = PersonaDataManager._validate_persona_payload(
                updated_persona_data
            )
            if normalized is None:
                return None

            persona_to_update = db.session.get(Persona, persona_id)
            if persona_to_update is None:
                return None

            old_image_url = persona_to_update.image_url or ""
            new_image_url = old_image_url
            created_image_file = False
            try:
                remove_image = updated_persona_data.get("remove_image") is True
                image_was_submitted = (
                    "image_url" in updated_persona_data
                    or "photo" in updated_persona_data
                )
                if remove_image:
                    new_image_url = ""
                elif image_was_submitted:
                    image_data = updated_persona_data.get(
                        "image_url",
                        updated_persona_data.get("photo"),
                    )
                    new_image_url, created_image_file = (
                        PersonaDataManager._prepare_persona_image(image_data)
                    )

                persona_to_update.first_name = normalized["first_name"]
                persona_to_update.last_name = normalized["last_name"]
                persona_to_update.image_url = new_image_url
                persona_to_update.age = normalized["age"]
                persona_to_update.role = normalized["role"]
                persona_to_update.nationality = normalized["nationality"]
                persona_to_update.description = normalized["description"]
                persona_to_update.gender = normalized["gender"]
                db.session.commit()
            except (OSError, RuntimeError, ValueError, SQLAlchemyError):
                db.session.rollback()
                if created_image_file and new_image_url:
                    try:
                        delete_saved_image(new_image_url, "Personas")
                    except (OSError, RuntimeError, ValueError):
                        logging.exception("Could not clean up an unused persona image")
                return None

            if (
                old_image_url
                and old_image_url != new_image_url
                and not PersonaDataManager._image_is_still_referenced(old_image_url)
            ):
                try:
                    delete_saved_image(old_image_url, "Personas")
                except (OSError, RuntimeError, ValueError):
                    logging.exception("Could not delete the previous persona image")
                    persona_to_update.image_url = old_image_url
                    try:
                        db.session.commit()
                    except SQLAlchemyError:
                        db.session.rollback()
                    if created_image_file and new_image_url:
                        try:
                            delete_saved_image(new_image_url, "Personas")
                        except (OSError, RuntimeError, ValueError):
                            logging.exception(
                                "Could not clean up the replacement persona image"
                            )
                    return None
            return persona_to_update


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
            image_to_delete = persona_to_delete.image_url or ""
            try:
                db.session.delete(persona_to_delete)
                if commit:
                    db.session.commit()
            except SQLAlchemyError:
                logging.error(
                    f"Fatal error while deleting persona {persona_id} from database")
                db.session.rollback()
                return None

            if (
                commit
                and image_to_delete
                and not PersonaDataManager._image_is_still_referenced(image_to_delete)
            ):
                try:
                    delete_saved_image(image_to_delete, "Personas")
                except (OSError, RuntimeError, ValueError):
                    logging.exception("Could not delete the persona image")
                    return None

            return persona_to_delete

