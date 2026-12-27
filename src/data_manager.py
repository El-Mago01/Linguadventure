"""
This module contains the handling of movie and Student data which is modeled in the models-module.
It creates an abstraction layer for the app-module by providing an interface tailored for
the storage of the data or fetching of movie related data externally by movie_data_fetcher-module
The service requests will come from the app-module. The data_manager takes of the fulfillment
of these requests by using the partners models and movie_data_fetcher.
"""

import logging
from src.models import Adventure, Student, Student_Adventure, Persona, Session, db, login_manager
from src.errors import StudentStorageError, AdventureStorageError
#Note, seems both db and login_manager are not used. However, they are forwarded to app.py. Do not remove!
from src.site_landing.data_manager import StudentDataManager
from src.adventures.data_manager import AdventureDataManager, PersonaDataManager
from src.adventures.catalog_backup import (
    export_catalog_backup,
    inspect_catalog_backup,
    restore_catalog_backup,
)
from src.play.data_manager import SessionDataManager, MessageDataManager
from typing import Any


class DataManager:
    """
    Data manager class.
    Data manager controls all the db services and the fetching of the required data
    and storing them in the right format

    Knows HOW to retrieve adventure/scene/session/student information
    Knows HOW to store adventure/scene/session/student data
    Knows HOW to update adventure/scene/session/student data
    Knows HOW to delete adventure/scene/session/student data
    """

    # =========================================================================
    # All class definitions related to Student management
    # See also in site_landing BluePrint (src.site_landing)
    # =========================================================================
    @staticmethod
    def get_all_students() -> list[Student]:
        return StudentDataManager.get_all_students()

    @staticmethod
    def get_student(received_student_data) -> dict | None:
        return StudentDataManager.get_student(received_student_data)

    @staticmethod
    def get_student_object(received_student_data) -> Student | None:
        return StudentDataManager.get_student_object(received_student_data)

    @staticmethod
    def student_exists(received_student_data) -> bool:
        return StudentDataManager.student_exists(received_student_data)

    @staticmethod
    def get_student_language(student_id:int) -> tuple[str|None, str]:
        return StudentDataManager.get_student_language(student_id)

    @staticmethod
    def get_student_target_locale(student_id: int) -> tuple[str | None, str]:
        return StudentDataManager.get_student_target_locale(student_id)

    @staticmethod
    def add_student(registration_info: dict) -> Student | None:
        return StudentDataManager.add_student(registration_info)

    @staticmethod
    def student_is_active(student_id: int) -> bool:
        return StudentDataManager.student_is_active(student_id)

    @staticmethod
    def delete_student(student_data: int | str | Student) -> tuple:
        return StudentDataManager.delete_student(student_data)

    @staticmethod
    def update_student(student_id: int, updated_info: dict) -> tuple[Student | None, str]:
        return StudentDataManager.update_student(student_id, updated_info)

    @staticmethod
    def make_admin(email: str) -> bool:
        return StudentDataManager.make_admin(email)

    # =========================================================================
    # All class definitions related to adventure storage management
    # See also in adventures BluePrint (src.adventures)
    # =========================================================================

    @staticmethod
    def export_catalog_backup(static_root, *, static_url_path="/static"):
        return export_catalog_backup(
            static_root,
            static_url_path=static_url_path,
        )

    @staticmethod
    def inspect_catalog_backup(backup):
        return inspect_catalog_backup(backup)

    @staticmethod
    def restore_catalog_backup(
        backup,
        static_root,
        *,
        static_url_path="/static",
    ):
        return restore_catalog_backup(
            backup,
            static_root,
            static_url_path=static_url_path,
        )

    @staticmethod
    def get_all_adventures(target_language=None) -> list[dict]|None:
        return AdventureDataManager.get_all_adventures(target_language)

    @staticmethod
    def list_admin_adventures(
        target_locale: str | None = None,
        statuses=None,
    ) -> list[dict]:
        return AdventureDataManager.list_admin_adventures(
            target_locale,
            statuses,
        )

    @staticmethod
    def list_published_adventures(target_locale: str) -> list[dict]:
        return AdventureDataManager.list_published_adventures(target_locale)

    @staticmethod
    def get_localization_source(source_id: int) -> Adventure | None:
        return AdventureDataManager.get_localization_source(source_id)

    @staticmethod
    def get_localization_source_scenes(source_id: int):
        return AdventureDataManager.get_localization_source_scenes(source_id)

    @staticmethod
    def find_adventure_family_locale_variant(
        family_id,
        target_locale: str,
    ) -> Adventure | None:
        return AdventureDataManager.find_adventure_family_locale_variant(
            family_id,
            target_locale,
        )

    @staticmethod
    def get_all_student_adventures(student_id: int) -> tuple[list[dict] | None, str]:
        return AdventureDataManager.get_all_student_adventures(student_id)

    @staticmethod
    def get_all_adventures_for_student(student_id: int) -> list[dict] | None:
        return AdventureDataManager.get_all_adventures_for_student(student_id)

    @staticmethod
    def store_adventure_evaluation(state, evaluation: dict) -> None | bool:
        return AdventureDataManager.store_adventure_evaluation(state, evaluation)

    @staticmethod
    def get_adventure(adventure_id: int) -> dict | None:
        return AdventureDataManager.get_adventure(adventure_id)

    @staticmethod
    def create_adventure(
        adventure: dict,
        creator,
    ) -> tuple[Adventure | None, str, str | None]:
        return AdventureDataManager.create_adventure(adventure,creator)

    @staticmethod
    def save_generated_adventure_draft(
        project,
        draft,
        creator,
        revision_history=None,
        administrator_id=None,
    ):
        return AdventureDataManager.save_generated_adventure_draft(
            project,
            draft,
            creator,
            revision_history,
            administrator_id,
        )

    @staticmethod
    def save_localized_adventure_draft(
        source_id,
        save_request,
        creator,
        revision_history=None,
        administrator_id=None,
    ):
        return AdventureDataManager.save_localized_adventure_draft(
            source_id,
            save_request,
            creator,
            revision_history,
            administrator_id,
        )

    @staticmethod
    def list_authoring_revisions(adventure_id: int):
        return AdventureDataManager.list_authoring_revisions(adventure_id)

    @staticmethod
    def get_authoring_revision(adventure_id: int, revision_number: int):
        return AdventureDataManager.get_authoring_revision(
            adventure_id,
            revision_number,
        )

    @staticmethod
    def get_ai_authoring_usage_summary() -> dict:
        return AdventureDataManager.get_ai_authoring_usage_summary()

    @staticmethod
    def get_authoring_readiness(adventure_id: int):
        return AdventureDataManager.get_authoring_readiness(adventure_id)

    @staticmethod
    def submit_adventure_for_review(
        adventure_id: int,
        *,
        content_fingerprint,
        warning_acceptances,
        administrator_id,
    ):
        return AdventureDataManager.submit_adventure_for_review(
            adventure_id,
            content_fingerprint=content_fingerprint,
            warning_acceptances=warning_acceptances,
            administrator_id=administrator_id,
        )

    @staticmethod
    def validate_adventure_payload(
        adventure: dict,
        *,
        require_overview_fields: bool,
    ) -> tuple[bool, str]:
        return AdventureDataManager.validate_adventure_payload(
            adventure,
            require_overview_fields=require_overview_fields,
        )

    @staticmethod
    def adventure_exists(adventure_id: int) -> bool:
        return AdventureDataManager.adventure_exists(adventure_id)

    @staticmethod
    def adventure_access_for_student(
        adventure_id: int,
        student_id: int,
        *,
        require_reservation: bool,
    ) -> tuple[bool, str]:
        return AdventureDataManager.adventure_access_for_student(
            adventure_id,
            student_id,
            require_reservation=require_reservation,
        )


    @staticmethod
    def act_deact_adventure(adventure_id: int, act_deact: bool) -> bool | None:
        return AdventureDataManager.act_deact_adventure(adventure_id, act_deact)


    @staticmethod
    def update_adventure(
        adventure_id: int,
        updated_adventure_data: dict,
    ) -> tuple[Adventure | None, str, str | None, str | None]:
        return AdventureDataManager.update_adventure(adventure_id, updated_adventure_data)


    @staticmethod
    def delete_adventure(adventure_id: int, commit: bool = True) -> Adventure | None:
        return AdventureDataManager.delete_adventure(adventure_id, commit)


    @staticmethod
    def reserve_adventure(adventure_id:int, student_id:int) -> tuple[None, str] | tuple[
        list[dict[Any, Any] | Student_Adventure], str] | tuple[list[dict[Any, Any]], str]:
        return  AdventureDataManager.reserve_adventure(adventure_id, student_id)


    @staticmethod
    def get_full_student_adventure_data(adventure_id, student_id) -> tuple[dict|None, str]:
        return AdventureDataManager.get_full_student_adventure_data(adventure_id, student_id)


    @staticmethod
    def change_adventure_status(adventure_id:int, student_id:int, new_status: str) -> tuple[bool, str]:
        return AdventureDataManager.change_adventure_status(adventure_id, student_id, new_status)


    @staticmethod
    def student_adventure_exists(adventure_id: int, student_id: int) -> bool:
        return AdventureDataManager.student_adventure_exists(adventure_id, student_id)


    @staticmethod
    def get_student_adventure(adventure_id: int, student_id: int, db_obj:bool=False) -> tuple[dict|Student_Adventure|None, str]:
        return AdventureDataManager.get_student_adventure(adventure_id, student_id, db_obj)

    @staticmethod
    def delete_student_adventures(student_id)-> tuple[list|None, str]:
        return AdventureDataManager.delete_student_adventures(student_id)

    @staticmethod
    def complete_and_unlock_scene(adventure_id: int, current_scene_id: int, student_id: int) -> tuple[bool|None, str]:
        return AdventureDataManager.complete_and_unlock_scene(adventure_id, current_scene_id, student_id)

    @staticmethod
    def scene_is_unlocked(adventure_id:int, student_id:int, scene_id: int) -> bool:
        return AdventureDataManager.scene_is_unlocked(adventure_id, student_id, scene_id)

    @staticmethod
    def all_scenes_completed(adventure_id:int, student_id:int)->bool:
        return AdventureDataManager.all_scenes_completed(adventure_id, student_id)

    @staticmethod
    def scene_is_last(adventure_id: int, scene_id: int) -> tuple[bool,str]:
        return AdventureDataManager.scene_is_last(adventure_id, scene_id)

    @staticmethod
    def scene_exists(adventure_id: int, scene_id: int) -> bool:
        return AdventureDataManager.scene_exists(adventure_id, scene_id)


    @staticmethod
    def set_current_scene(adventure_id: int, student_id: int, current_scene: int) -> tuple[bool, str]:
        return AdventureDataManager.set_current_scene(adventure_id, student_id, current_scene)

    @staticmethod
    def get_number_of_scenes(adventure_id: int) -> int:
        return AdventureDataManager.get_number_of_scenes(adventure_id)

    @staticmethod
    def get_all_scenes(adventure_id:int)-> tuple[list[dict|None], str]:
        return AdventureDataManager.get_all_scenes(adventure_id)

    @staticmethod
    def get_scene_status(adventure_id:int, scene_id:int, student_id:int)->tuple[bool|None, str]:
        return AdventureDataManager.get_scene_status(adventure_id, scene_id, student_id)
    # =============================================================================================
    # ======================********* Persona Data Management ********=============================
    # =============================================================================================

    @staticmethod
    def create_persona(persona: dict) -> tuple[Persona|None, str]:
        return PersonaDataManager.create_persona(persona)

    @staticmethod
    def get_all_personas() -> list[Persona|None]:
        return PersonaDataManager.get_all_personas()

    @staticmethod
    def list_personas_for_locale(
        target_locale: str,
        *,
        include_retired: bool = False,
    ) -> list[Persona]:
        return PersonaDataManager.list_personas_for_locale(
            target_locale,
            include_retired=include_retired,
        )

    @staticmethod
    def get_persona(persona_id: int) -> Persona | None:
        return PersonaDataManager.get_persona(persona_id)


    @staticmethod
    def update_persona(persona_id: int, updated_persona_data: dict) -> Persona|None:
        return PersonaDataManager.update_persona(persona_id, updated_persona_data)


    @staticmethod
    def delete_persona(persona_id: int, commit: bool = True) -> Persona | None:
        return PersonaDataManager.delete_persona(persona_id, commit)


    # =============================================================================================
    # ======================********* Session Data Management ********=============================
    # =============================================================================================

    @staticmethod
    def get_session_data_by_id(session_id: int) -> tuple[dict|None, str]:
        return SessionDataManager.get_session_data_by_id(session_id)


    @staticmethod
    def session_exists(session_id:int) -> bool:
        return SessionDataManager.session_exists(session_id)


    @staticmethod
    def store_session_data(adventure_id:int, scene_id: int, student_id, session_data) -> tuple[Session | None, str]:
        return SessionDataManager.store_session_data(adventure_id, scene_id, student_id, session_data)


    @staticmethod
    def get_all_session_data_for_scene(adventure_id: int, scene_id: int, student_id: int)-> list[dict] | None:
        return SessionDataManager.get_all_session_data_for_scene(adventure_id, scene_id, student_id)


    @staticmethod
    def get_nr_of_sessions_for_scene(adventure_id: int, scene_id: int, student_id:int)->int:
        return SessionDataManager.get_nr_of_sessions_for_scene(adventure_id, scene_id, student_id)

    @staticmethod
    def get_full_student_adventure_sessions_data(adventure_id:int, student_id) -> tuple[dict|None, str]:
        return SessionDataManager.get_full_student_adventure_sessions_data(adventure_id, student_id)

    @staticmethod
    def get_session_data(adventure_id: int, student_id: int) -> tuple[dict | None, str]:
        return SessionDataManager.get_session_data(adventure_id, student_id)

    @staticmethod
    def get_sessions_data(student_id: int) -> tuple[list|None, str]:
        return SessionDataManager.get_sessions_data(student_id)

    @staticmethod
    def delete_session_data(session_id: int, commitment) -> tuple[dict|None, str]:
        return SessionDataManager.delete_session_data(session_id, commitment)

    # =============================================================================================
    # ======================********* Message Data Management ********=============================
    # =============================================================================================
    @staticmethod
    def delete_messages_data(session_id, commitment:bool=True) -> tuple[dict|None, str]:
        return MessageDataManager.delete_messages_data(session_id, commitment)
