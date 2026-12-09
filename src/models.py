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
from flask_login import LoginManager, UserMixin
from flask_sqlalchemy import SQLAlchemy

# from app import app

db = SQLAlchemy()              #initialize SQLAlchemy
login_manager = LoginManager() #Initialize Flask-Login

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
    title = db.Column(db.String(100), nullable=False)
    creator = db.Column(db.String(100))
    language = db.Column(db.String(100))
    level = db.Column(db.String(10))
    minutes = db.Column(db.Integer)
    current_scene = db.Column(db.Integer)
    setting = db.Column(db.String(200))
    description = db.Column(db.String(200))
    intro = db.Column(db.String(200))
    objectives = db.Column(db.String(200))
    story_outline = db.Column(db.String(500))
    cliff_hanger = db.Column(db.String(200))
    image_url = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def __repr__(self):
        return f"{
            self.adventure_id}: {
            self.title},\n {
            self.creator},\n {
            self.language},\n {
            self.level},\n {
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
            self.level},\n {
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
        adventure["title"] = self.title
        adventure["creator"] = self.creator
        adventure["language"] = self.language
        adventure["level"] = self.level
        adventure["setting"] = self.setting
        adventure["description"] = self.description
        adventure["intro"] = self.intro
        adventure["minutes"] = self.minutes
        adventure["objectives"] = self.objectives
        adventure["story_outline"] = self.story_outline
        adventure["cliff_hanger"] = self.cliff_hanger
        adventure["image_url"] = self.image_url
        adventure["is_active"] = self.is_active
        return adventure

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
    title = db.Column(db.String(150))
    situation = db.Column(db.String)
    goal = db.Column(db.String)
    steps = db.Column(db.String)
    location = db.Column(db.String(100))
    intro = db.Column(db.String)
    vocabulary = db.Column(db.String(400))
    grammar = db.Column(db.String(400))
    must=db.Column(db.String(400))
    must_not=db.Column(db.String(400))
    exit = db.Column(db.String(400))
    ending=db.Column(db.String(400))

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
        scene["persona_id"] = self.persona_id
        scene["title"] = self.title
        scene["situation"] = self.situation
        scene["goal"] = self.goal
        scene["steps"] = self.steps
        scene["location"] = self.location
        scene["intro"] = self.intro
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
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    nationality = db.Column(db.String(100))
    description = db.Column(db.String(400), nullable=False)
    gender = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    role = db.Column(db.String, nullable=False)
    image_url = db.Column(db.String(100))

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
        persona_data["first_name"] = self.first_name
        persona_data["last_name"] = self.last_name
        persona_data["nationality"] = self.nationality
        persona_data["description"] = self.description
        persona_data["gender"] = self.gender
        persona_data["age"] = self.age
        persona_data["role"] = self.role
        persona_data["image_url"] = self.image_url
        return persona_data


