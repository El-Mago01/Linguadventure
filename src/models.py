"""
This module contains the handling of the database for the linguAdventure model.
The graphical overview of this model can be found here:

It helps the data_manager to create an abstraction layer for the app-module
by providing an interface tailored for the storage of the data or fetching
of movie related data externally by movie_data_fetcher-module.
The service requests will come from the app-module. The data_manager will
take care of the fulfillment of these requests by using the partners models and
movie_data_fetcher.
"""
import datetime
from uuid import uuid4

from flask_login import LoginManager, UserMixin
from flask_sqlalchemy import SQLAlchemy

from src.adventures.locale_registry import (
    SUPPORTED_CONTENT_LOCALES,
    content_slug,
    legacy_language_for_locale,
    normalize_content_locale,
)

# from app import app

db = SQLAlchemy()              #initialize SQLAlchemy
login_manager = LoginManager() #Initialize Flask-Login

ADVENTURE_COMPLEXITIES = ("simple", "moderate", "complex")

# ================================================================================
# User class (inheriting from db.Model class)
# ================================================================================
class Student(UserMixin, db.Model):
    """
    Student model

    """

    __tablename__ = "student"
    student_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    gender = db.Column(db.String(10))
    registration_date = db.Column(db.DateTime, nullable=False, default=datetime.datetime.now(datetime.UTC))
    age = db.Column(db.Integer)
    occupation = db.Column(db.String(100))
    original_language = db.Column(db.String(100))
    target_language = db.Column(db.String(100))
    current_level = db.Column(db.String(100))
    is_admin = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # movies = db.relationship("Movie", backref="user", cascade="all, delete-orphan")

    def get_id(self):
        return str(self.student_id)

    def __repr__(self):
        return f"{self.student_id}: {self.first_name} {self.last_name},\n"

    def __str__(self):
        return f"{self.student_id}: {self.first_name} {self.last_name},\n"

    def serialize(self):
        student_data = {}
        student_data["first_name"] = self.first_name
        student_data["last_name"] = self.last_name
        student_data["email"] = self.email
        # student_data["password_hash"] = self.password_hash
        student_data["gender"] = self.gender
        student_data["age"] = self.age
        student_data["occupation"] = self.occupation
        student_data["original_language"] = self.original_language
        student_data["target_language"] = self.target_language
        student_data["current_level"] = self.current_level
        student_data["is_admin"] = self.is_admin
        student_data["is_active"] = self.is_active
        student_data["student_id"] = self.student_id
        return student_data

@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(Student, int(user_id))
    except (TypeError, ValueError):
        return None
# ================================================================================
# Portable content families
# ================================================================================
class AdventureFamily(db.Model):
    __tablename__ = "adventure_family"

    family_id = db.Column(
        db.Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.datetime.now(datetime.UTC),
    )


class PersonaFamily(db.Model):
    __tablename__ = "persona_family"

    family_id = db.Column(
        db.Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.datetime.now(datetime.UTC),
    )


# ================================================================================
# Adventure class (inheriting from db.Model class)
# ================================================================================
class Adventure(db.Model):
    """
    Adventure model
    """

    # Define all the Movie properties
    __tablename__ = "adventure"
    # Link Movie to User
    adventure_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )
    content_id = db.Column(
        db.Uuid(as_uuid=True), nullable=False, unique=True, default=uuid4
    )
    family_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("adventure_family.family_id"),
        nullable=False,
    )
    family = db.relationship("AdventureFamily", backref="variants")
    source_content_id = db.Column(db.Uuid(as_uuid=True), nullable=True)
    slug = db.Column(db.String(100), nullable=False)
    target_locale = db.Column(db.String(35), nullable=False, default="pt-PT")
    authoring_locale = db.Column(db.String(35), nullable=False, default="en-GB")
    version = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(12), nullable=False, default="draft")
    title = db.Column(db.String(100), nullable=False)
    creator = db.Column(db.String(100))
    complexity = db.Column(db.String(10), nullable=False)
    minutes = db.Column(db.Integer, nullable=False, default=10)
    current_scene = db.Column(db.Integer)
    setting = db.Column(db.String(200))
    description = db.Column(db.String(200))
    intro = db.Column(db.String(200))
    objectives = db.Column(db.String(200))
    story_outline = db.Column(db.String(500))
    cliff_hanger = db.Column(db.String(200))
    poster_visual_direction = db.Column(db.String(1000), nullable=False, default="")
    image_url = db.Column(db.String(100))
    __table_args__ = (
        db.UniqueConstraint(
            "family_id",
            "target_locale",
            "version",
            name="uq_adventure_family_locale_version",
        ),
        db.UniqueConstraint(
            "target_locale",
            "slug",
            "version",
            name="uq_adventure_locale_slug_version",
        ),
        db.CheckConstraint(
            "target_locale IN ("
            + ", ".join(repr(locale) for locale in SUPPORTED_CONTENT_LOCALES)
            + ")",
            name="ck_adventure_target_locale",
        ),
        db.CheckConstraint(
            "authoring_locale IN ("
            + ", ".join(repr(locale) for locale in SUPPORTED_CONTENT_LOCALES)
            + ")",
            name="ck_adventure_authoring_locale",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'review', 'published', 'retired')",
            name="ck_adventure_status",
        ),
        db.CheckConstraint(
            "complexity IN ('simple', 'moderate', 'complex')",
            name="ck_adventure_complexity",
        ),
        db.CheckConstraint("version >= 1", name="ck_adventure_version"),
        db.CheckConstraint(
            "minutes >= 1 AND minutes <= 120", name="ck_adventure_minutes"
        ),
    )

    def __init__(self, **kwargs):
        language = kwargs.pop("language", None)
        is_active = kwargs.pop("is_active", None)
        super().__init__(**kwargs)
        if not self.target_locale:
            self.target_locale = normalize_content_locale(
                language, default="pt-PT"
            )
        elif language is not None and "target_locale" not in kwargs:
            self.target_locale = normalize_content_locale(language)
        if self.family is None and self.family_id is None:
            self.family = AdventureFamily()
        if not self.slug:
            self.slug = content_slug(self.title, fallback="adventure")
        if is_active is not None:
            self.is_active = bool(is_active)

    @property
    def language(self) -> str:
        return legacy_language_for_locale(self.target_locale)

    @language.setter
    def language(self, value: str) -> None:
        self.target_locale = normalize_content_locale(value, default="pt-PT")

    @property
    def is_active(self) -> bool:
        return self.status == "published"

    @is_active.setter
    def is_active(self, value: bool) -> None:
        self.status = "published" if value else "draft"

    def __repr__(self):
        return f"{
            self.adventure_id}: {
            self.title},\n {
            self.creator},\n {
            self.language},\n {
            self.complexity},\n {
            self.setting},\n {
            self.description}, \n {
            self.objectives}, \n {
            self.story_outline}, \n {
            self.cliff_hanger}, \n {
            self.image_url}, \n {
            self.is_active
            }"

    def __str__(self):
        return f"{
            self.adventure_id}: {
            self.title},\n {
            self.creator},\n {
            self.language},\n {
            self.complexity},\n {
            self.setting},\n {
            self.description}, \n {
            self.objectives}, \n {
            self.story_outline}, \n {
            self.cliff_hanger}, \n {
            self.image_url}, \n {
            self.is_active
            }"

    def serialize(self)->dict:
        adventure = {}
        adventure["adventure_id"] = self.adventure_id
        adventure["content_id"] = str(self.content_id)
        adventure["family_id"] = str(self.family_id)
        adventure["source_content_id"] = (
            str(self.source_content_id) if self.source_content_id else None
        )
        adventure["slug"] = self.slug
        adventure["target_locale"] = self.target_locale
        adventure["target_language"] = self.language
        adventure["authoring_locale"] = self.authoring_locale
        adventure["version"] = self.version
        adventure["status"] = self.status
        adventure["title"] = self.title
        adventure["creator"] = self.creator
        adventure["language"] = self.language
        adventure["complexity"] = self.complexity
        adventure["setting"] = self.setting
        adventure["description"] = self.description
        adventure["intro"] = self.intro
        adventure["minutes"] = self.minutes
        adventure["objectives"] = self.objectives
        adventure["story_outline"] = self.story_outline
        adventure["cliff_hanger"] = self.cliff_hanger
        adventure["poster_visual_direction"] = self.poster_visual_direction
        adventure["image_url"] = self.image_url
        adventure["is_active"] = self.is_active
        return adventure


class AuthoringRevision(db.Model):
    """One accepted browser-local AI authoring state saved with an adventure."""

    __tablename__ = "authoring_revision"

    revision_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    adventure_id = db.Column(
        db.Integer,
        db.ForeignKey("adventure.adventure_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_number = db.Column(db.Integer, nullable=False)
    workflow = db.Column(db.String(20), nullable=False)
    stage = db.Column(db.String(20), nullable=False)
    operation = db.Column(db.String(40), nullable=False)
    snapshot_json = db.Column(db.JSON, nullable=False)
    change_json = db.Column(db.JSON, nullable=False, default=list)
    summary = db.Column(db.String(500), nullable=False)
    administrator_feedback = db.Column(db.String(2000))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False)
    content_fingerprint = db.Column(db.String(64), nullable=False)
    administrator_id = db.Column(
        db.Integer,
        db.ForeignKey("student.student_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    parent_revision_number = db.Column(db.Integer)
    restored_revision_number = db.Column(db.Integer)
    provenance_available = db.Column(db.Boolean, nullable=False, default=True)
    model_name = db.Column(db.String(200))
    model_temperature = db.Column(db.Float)
    prompt_identifier = db.Column(db.String(200))
    prompt_fingerprint = db.Column(db.String(64))
    request_fingerprint = db.Column(db.String(64))
    result_fingerprint = db.Column(db.String(64))
    provenance_receipt = db.Column(db.Text)
    source_content_id = db.Column(db.Uuid(as_uuid=True))

    adventure = db.relationship(
        "Adventure",
        backref=db.backref(
            "authoring_revisions",
            cascade="all, delete-orphan",
            passive_deletes=True,
            order_by="AuthoringRevision.revision_number",
        ),
    )

    __table_args__ = (
        db.UniqueConstraint(
            "adventure_id",
            "revision_number",
            name="uq_authoring_revision_adventure_number",
        ),
        db.CheckConstraint(
            "revision_number >= 1 AND revision_number <= 100",
            name="ck_authoring_revision_number",
        ),
        db.CheckConstraint(
            "workflow IN ('creator', 'localizer')",
            name="ck_authoring_revision_workflow",
        ),
    )


class AdventureReadinessReview(db.Model):
    """Evidence saved when an administrator submits a draft for review."""

    __tablename__ = "adventure_readiness_review"

    review_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    adventure_id = db.Column(
        db.Integer,
        db.ForeignKey("adventure.adventure_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_fingerprint = db.Column(db.String(64), nullable=False)
    report_json = db.Column(db.JSON, nullable=False)
    warning_acceptances_json = db.Column(db.JSON, nullable=False)
    administrator_id = db.Column(
        db.Integer,
        db.ForeignKey("student.student_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    submitted_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.datetime.now(datetime.UTC),
    )

    adventure = db.relationship(
        "Adventure",
        backref=db.backref(
            "readiness_reviews",
            cascade="all, delete-orphan",
            passive_deletes=True,
            order_by="AdventureReadinessReview.review_id",
        ),
    )

class Student_Adventure(db.Model):
    """
    Student_Adventure model. This table embodies the N:N relationship between Student and Adventure.
    I.e. an adventure can be used by various students, and a student can use various adventures.
    """

    # Define all the Movie properties
    __tablename__ = "student_adventure"
    # Link Movie to User
    adventure_id = db.Column(
        db.Integer, db.ForeignKey("adventure.adventure_id"), primary_key=True
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.student_id"), primary_key=True
    )
    current_scene_id = db.Column(
        db.Integer, db.ForeignKey("scene.scene_id")
    )
    status_code = db.Column(db.String(100), nullable=False, default="")

    adventure_achievement = db.Column(db.String(400),default="")
    # What did the student achieve in this adventure? Was the goal of the adventure achieved? What steps did the student take to achieve this?.

    estimated_CEFR_level = db.Column(db.String(10), default="")
    # Literal["A1", "A2", "B1", "B2", "C1", "C2"]
    # "Classify the CEFR level of the student use of communication. Make an estimate as good as you can.

    strengths = db.Column(db.String(600), default="")
    # What strengths did the student show during the conversation. Separated the items via ';'

    areas_to_improve = db.Column(db.String(650),default="")
    # What improvement areas were identified. Separate items via ';'

    practice_tips = db.Column(db.String(500),default="")
    # What tips can you give the student to improve for a next practice

    missing_to_next_level = db.Column(db.String(500), default="")

    status = db.Column(db.String(12), nullable=False, default="Not started")
    # The value should reflect the "status_code", aiming for the FE visualization

    progress_percent = db.Column(db.Float, nullable=False, default=0.0)

    total_scenes = db.Column(db.Integer, nullable=False, default=2)

    completed_scenes = db.Column(db.Integer, nullable=False, default=0)

    adventure_completed = db.Column(db.Boolean, nullable=False, default=False)



    def __repr__(self):
        return f"{
            self.adventure_id}: {
            self.student_id},\n {
            self.current_scene_id},\n {
            self.status_code}"

    def __str__(self):
        return f"{
            self.adventure_id}: {
            self.student_id},\n {
            self.current_scene_id},\n {
            self.status_code}"

    def serialize(self) -> dict:
            student_adventure = {}
            student_adventure["adventure_id"] = self.adventure_id
            student_adventure["student_id"] = self.student_id
            student_adventure["current_scene_id"] = self.current_scene_id
            student_adventure["status_code"] = self.status_code
            student_adventure["adventure_achievement"] = self.adventure_achievement
            student_adventure["estimated_CEFR_level"] = self.estimated_CEFR_level
            student_adventure["strengths"] = self.strengths
            student_adventure["areas_to_improve"] = self.areas_to_improve
            student_adventure["practice_tips"] = self.practice_tips
            student_adventure["missing_to_next_level"] = self.missing_to_next_level
            student_adventure["status"] = self.status
            student_adventure["progress_percent"] = self.progress_percent
            student_adventure["total_scenes"] = self.total_scenes
            student_adventure["completed_scenes"] = self.completed_scenes
            student_adventure["adventure_completed"] = self.adventure_completed

            return student_adventure


class Scene(db.Model):
    """
     Scene model. This table holds references to all the available scenes. Together with adventure_id and scene_order_nr,
     it defines the exact adventure and order within that adventure. Note, 1 scene belongs to 1 adventure only.
     the exact
     """

    # Define all the Scene properties
    __tablename__ = "scene"
    scene_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )

    adventure_id = db.Column(
        db.Integer, db.ForeignKey("adventure.adventure_id")
    )
    persona_id = db.Column(
        db.Integer, db.ForeignKey("persona.persona_id")
    )
    scene_order_nr = db.Column(             # order number starting with 1
        db.Integer, nullable=False, default=0
    )
    scene_key = db.Column(db.String(100), nullable=False)
    title = db.Column(db.String(150))
    situation = db.Column(db.String)
    goal = db.Column(db.String)
    steps = db.Column(db.String)
    location = db.Column(db.String(100))
    intro = db.Column(db.String)
    learning_focus = db.Column(db.String, nullable=False, default="")
    vocabulary = db.Column(db.String(400))
    grammar = db.Column(db.String(400))
    must=db.Column(db.String(400))
    must_not=db.Column(db.String(400))
    exit = db.Column(db.String(400))
    ending=db.Column(db.String(400))

    __table_args__ = (
        db.UniqueConstraint(
            "adventure_id", "scene_key", name="uq_scene_adventure_key"
        ),
        db.UniqueConstraint(
            "adventure_id", "scene_order_nr", name="uq_scene_adventure_order"
        ),
        db.CheckConstraint(
            "scene_order_nr >= 1",
            name="ck_scene_order",
        ),
    )

    def __init__(self, **kwargs):
        legacy_learning_focus = kwargs.pop("language", None)
        super().__init__(**kwargs)
        if legacy_learning_focus is not None and not self.learning_focus:
            self.learning_focus = str(legacy_learning_focus)
        if not self.scene_key:
            self.scene_key = content_slug(
                f"scene-{self.scene_order_nr}-{self.title or 'scene'}",
                fallback="scene",
            )

    def __repr__(self):
        return f"{
        self.adventure_id}: {
        self.scene_id},\n {
        self.scene_order_nr},\n {
        self.goal},\n {
        self.intro}, \n {
        self.must} \n{
        self.steps
        }"


    def __str__(self):
        return f"{
        self.adventure_id}: {
        self.scene_id},\n {
        self.scene_order_nr},\n {
        self.goal},\n {
        self.intro}, \n {
        self.must} \n{
        self.steps
        }"

    def serialize(self)->dict:
        scene = {}
        scene["scene_id"] = self.scene_id
        scene["adventure_id"] = self.adventure_id
        scene["scene_order_nr"] = self.scene_order_nr
        scene["scene_key"] = self.scene_key
        scene["persona_id"] = self.persona_id
        scene["title"] = self.title
        scene["situation"] = self.situation
        scene["goal"] = self.goal
        scene["steps"] = self.steps
        scene["location"] = self.location
        scene["intro"] = self.intro
        scene["learning_focus"] = self.learning_focus
        scene["language"] = self.learning_focus
        scene["vocabulary"] = self.vocabulary
        scene["grammar"] = self.grammar
        scene["must"] = self.must
        scene["must_not"] = self.must_not
        scene["exit"] = self.exit
        scene["ending"] = self.ending
        return scene

class Session(db.Model):
    """
     Session model. This table holds references to all the available scenes. Together with adventure_id and scene_order_nr,
     it defines the exact adventure and order within that adventure. Note, 1 scene belongs to 1 adventure only.
     the exact
     """

    # Define all the Movie properties
    __tablename__ = "session"
    # Link Movie to User
    session_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )
    adventure_id = db.Column(
        db.Integer, db.ForeignKey("adventure.adventure_id")
    )
    scene_id = db.Column(
        db.Integer, db.ForeignKey("scene.scene_id")
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.student_id")
    )
    session_achievement = db.Column(db.String)
    used_words = db.Column(db.String)
    used_phrases = db.Column(db.String)
    grammar_tips = db.Column(db.String)
    improve_next = db.Column(db.String)
    scene_status = db.Column(db.String)
    # sessions can be repeated. sequence_nr will indicate how many sessions exists for this scene/student/adventure
    sequence_nr = db.Column(db.Integer, nullable=False)
    estimated_CEFR_level = db.Column(db.String)
    completed_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True,
        default=lambda: datetime.datetime.now(datetime.UTC),
    )

    def serialize(self)->dict:
        session_data = {}
        session_data["adventure_id"] = self.adventure_id
        session_data["session_id"] = self.session_id
        session_data["scene_id"] = self.scene_id
        session_data["student_id"] = self.student_id
        session_data["session_achievement"] = self.session_achievement
        session_data["used_words"] = self.used_words
        session_data["used_phrases"] = self.used_phrases
        session_data["grammar_tips"] = self.grammar_tips
        session_data["improve_next"] = self.improve_next
        session_data["scene_status"] = self.scene_status
        session_data["sequence_nr"] = self.sequence_nr
        session_data["estimated_CEFR_level"] = self.estimated_CEFR_level
        session_data["completed_at"] = (
            self.completed_at.isoformat() if self.completed_at else None
        )
        return session_data


    def __repr__(self):
        return f"{
        self.session_id}: {
        self.scene_id},\n {
        self.used_words},\n {
        self.session_achievement}"

    def __str__(self):
        return f"{
        self.session_id}: {
        self.scene_id},\n {
        self.used_words},\n {
        self.session_achievement}"


class Message(db.Model):
    """
    A message is a conversation element either coming from the Student or the AI-actor. The base data consists of
    the entry + a correction in case the message comes from the student and there is something to improve in the
    text. A message can have its origin from an audio message or from a text chat.
    """
    __tablename__ = "message"

    message_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )

    session_id = db.Column(
        db.Integer, db.ForeignKey("session.session_id")
    )

    sequence_nr = db.Column(db.Integer)
    __table_args__ = (
        db.UniqueConstraint(
            session_id, sequence_nr,
            name="uq_message_session_sequence"
        ),
    )
    student_message = db.Column(db.String) # Either HumanMessage or AIMessage
    persona_message = db.Column(db.String)
    correction = db.Column(db.String) # only for HumanMessage
    audio_content = db.Column(db.String) # the transcribed audio message or chat message
    source = db.Column(db.String) # audio or chat
    audio_link = db.Column(db.String) # linked to the stored audio message

    def serialize(self)->dict:
        message_data = {}
        message_data["message_id"] = self.message_id
        message_data["session_id"] = self.session_id
        message_data["sequence_nr"] = self.sequence_nr
        message_data["student_message"] = self.student_message
        message_data["persona_message"] = self.persona_message
        message_data["correction"] = self.correction
        message_data["audio_content"] = self.audio_content
        message_data["source"] = self.source
        message_data["audio_link"] = self.audio_link
        return message_data


    def __repr__(self):
        return f"{
        self.message_id}: {
        self.session_id},\n {
        self.sequence_nr},\n {
        self.student_message}"


    def __str__(self):
        return f"{
        self.message_id}: {
        self.session_id},\n {
        self.sequence_nr},\n {
        self.student_message}"


class Persona(db.Model):
    """
     Persona model. This table holds references to all the available Personas and their traits and role.
     As such, a persona can be used for multiple scenes
     """

    # Define all the Movie properties
    __tablename__ = "persona"
    # Link Movie to User
    persona_id = db.Column(
        db.Integer, primary_key=True, nullable=False, autoincrement=True, unique=True
    )
    content_id = db.Column(
        db.Uuid(as_uuid=True), nullable=False, unique=True, default=uuid4
    )
    family_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("persona_family.family_id"),
        nullable=False,
    )
    family = db.relationship("PersonaFamily", backref="variants")
    source_content_id = db.Column(db.Uuid(as_uuid=True), nullable=True)
    slug = db.Column(db.String(100), nullable=False)
    target_locale = db.Column(db.String(35), nullable=False, default="pt-PT")
    version = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(12), nullable=False, default="draft")
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    nationality = db.Column(db.String(100))
    description = db.Column(db.String(400), nullable=False)
    gender = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    role = db.Column(db.String, nullable=False)
    portrait_description = db.Column(db.String(2000), nullable=False, default="")
    image_url = db.Column(db.String(100))

    __table_args__ = (
        db.UniqueConstraint(
            "family_id",
            "target_locale",
            "version",
            name="uq_persona_family_locale_version",
        ),
        db.UniqueConstraint(
            "target_locale",
            "slug",
            "version",
            name="uq_persona_locale_slug_version",
        ),
        db.CheckConstraint(
            "target_locale IN ("
            + ", ".join(repr(locale) for locale in SUPPORTED_CONTENT_LOCALES)
            + ")",
            name="ck_persona_target_locale",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'review', 'published', 'retired')",
            name="ck_persona_status",
        ),
        db.CheckConstraint("version >= 1", name="ck_persona_version"),
        db.CheckConstraint("age >= 4 AND age <= 130", name="ck_persona_age"),
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if self.family is None and self.family_id is None:
            self.family = PersonaFamily()
        if not self.slug:
            self.slug = content_slug(
                f"{self.first_name or ''}-{self.last_name or ''}",
                fallback="persona",
            )

    def __repr__(self):
        return f"{
        self.persona_id}: {
        self.first_name},\n {
        self.last_name},\n {
        self.nationality},\n {
        self.gender},\n {
        self.age},\n {
        self.role},\n {
        self.image_url}"


    def __str__(self):
        return f"{
        self.persona_id}: {
        self.first_name},\n {
        self.last_name},\n {
        self.nationality},\n {
        self.gender},\n {
        self.age},\n {
        self.role},\n {
        self.image_url}"

    def serialize(self)->dict:
        persona_data = {}
        persona_data["persona_id"] = self.persona_id
        persona_data["content_id"] = str(self.content_id)
        persona_data["family_id"] = str(self.family_id)
        persona_data["source_content_id"] = (
            str(self.source_content_id) if self.source_content_id else None
        )
        persona_data["slug"] = self.slug
        persona_data["target_locale"] = self.target_locale
        persona_data["version"] = self.version
        persona_data["status"] = self.status
        persona_data["first_name"] = self.first_name
        persona_data["last_name"] = self.last_name
        persona_data["nationality"] = self.nationality
        persona_data["description"] = self.description
        persona_data["gender"] = self.gender
        persona_data["age"] = self.age
        persona_data["role"] = self.role
        persona_data["portrait_description"] = self.portrait_description
        persona_data["image_url"] = self.image_url
        return persona_data


