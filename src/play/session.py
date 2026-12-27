
import openai
from openai import APIConnectionError
from flask_login import current_user
from flask import session
import os
import json
import re
from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError



load_dotenv()  # Load environment variables from .env file

from typing import Literal, Any
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langchain.chat_models import init_chat_model
from pydantic import BaseModel, Field
from src.play.state import State
from src.data_manager import DataManager as dm
from src.support_functions import normalize_CEFR_level
from langfuse.langchain import CallbackHandler
from langfuse import observe, get_client


TRACE_PROJECT = "LinguAdventure"

api_key = os.environ.get("OPENAI_API_KEY")
MAX_CYCLE = 15

CONVERSATION_MODEL_NAME = os.getenv(
    "OPENAI_CONVERSATION_MODEL", "gpt-4.1-mini"
)
llm=init_chat_model(model=CONVERSATION_MODEL_NAME, temperature=0.4)

# llm=init_chat_model(model="gpt-5-mini", temperature=0.3)
REQUIRED = [
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
]


for name in REQUIRED:
    value = os.getenv(name)
    print(name, "OK" if value else "MISSING")

def build_config(
    thread_id: str,
    student_id: int,
    adventure_id: int,
    scene_id: int,
    target_language: str,
    ):
    """
    Create LangFuse tracing config for one run (1 session).
    Basically from receiving the student message until the
    message is answered by Persona, AI-agent corrected
    the language. If an AI agent believes the goal of the scene was achieved
    the session evaluation of the scene is included. The same applies
    when this scene was actually the last one of the adventure and all other
    scenes were finished also. Then the
    adventure_evaluation (max route) is included.
    What this does:
        callbacks tells LangChain to send the run to LangFuse;
        run_name gives the trace a name you can look for;
        metadata stores safe facts about the run;
        tags help you filter related traces in the dashboard.
    """

    return {
        # This is Required by the LangGraph InMemorySaver
        "configurable": {
            "thread_id": thread_id,
        },
        # Enables detailed LangChain/LangGraph tracing
        "callbacks": [CallbackHandler()],

        # Stable name describing this operation
        "run_name": "linguadventure.scene_turn", # Run_name labels a LangChain/LangGraph execution

        # Normal metadata helps you filter and inspect traces. It is observability data,
        # not graph state and not prompt content. Langfuse documents these special metadata
        # fields as the simplest way to set trace attributes dynamically.
        "metadata": {
            "langfuse_trace_name": "linguadventure.scene_turn",
            "langfuse_user_id": f"student-{student_id}",
            "langfuse_session_id": thread_id,
            "adventure_id": adventure_id,
            "scene_id": scene_id,
            "target_language": target_language,
            "feature": "scene_player",
            "model_name": CONVERSATION_MODEL_NAME,
            "model_purpose": "conversation_and_evaluation",
        },
        "tags": ["linguadventure", "scene-player"],
    }

langfuse = get_client()
class MessageClassifier(BaseModel):
    action_to_take: Literal["continue", "finish"] = Field(
        ...,         # make this argument mandatory
        description="Classify if the goal of the conversation is achieved or not."
    )
    missing: str|None = Field(
        default=None, # make this argument optional
        description="What is currently missing in the conversation to achieve the goal?"
    )


class ClosingPersonaMessage(BaseModel):
    message: str = Field(
        ...,
        description="The persona's final declarative message in the target language.",
    )
    expects_reply: bool = Field(
        ...,
        description="Must be false because the conversation has ended.",
    )


class OrdinaryPersonaMessage(BaseModel):
    message: str = Field(
        ...,
        description="The persona's complete response in the target language.",
    )
    response_state: Literal["answered", "awaiting_learner", "deferred"] = Field(
        ...,
        description=(
            "Whether the response provides its outcome, asks for learner input, "
            "or improperly promises to return later."
        ),
    )

class AdventureEvaluationScheme(BaseModel):
    adventure_achievement: str = Field(
        ...,
        description="What did the student achieve in this adventure. Was the goal of the adventure achieved? What steps did the student take to achieve this?."
    )
    estimated_CEFR_level: Literal["A1", "A2", "B1", "B2", "C1", "C2"] = Field(
        ...,         # make this argument mandatory
        description="Classify the CEFR level of the student use of communication. Make an estimate as good as you can."
    )
    strengths: str | None = Field(
        default=None, # make this argument optional
        description="What strengths did the student demonstrate in the of language in this adventure. Separate the elements via ';'"
    )
    areas_to_improve: str|None = Field(
        default=None, # make this argument optional
        description="What improvement areas did you identify. Separate the elements via ';'"
    )
    missing_to_next_level: str|None = Field(
        ...,         # make this argument mandatory
        description="What to pay attention to to get to the next CEFR level. Separate attention areas via ';'"
    )
    practice_tips: str|None = Field(
        default=None, # make this argument optional
        description="What recommendations or tips can you give the student to improve for a next practice"
    )

class SessionEvaluationScheme(BaseModel):
    session_achievement: str = Field(
        ...,         # make this argument mandatory
        description="What did the student achieve in this session? E.g. what information did the student gain?"
    )
    estimated_CEFR_level: Literal["A1", "A2", "B1", "B2", "C1", "C2"] = Field(
        ...,         # make this argument mandatory
        description="Classify the CEFR level of the student use of communication. Make an estimate as good as you can."
    )
    strengths: str|None = Field(
        ...,         # make this argument mandatory
        description="What words did the student use that were correct and part of the provided vocabulary. Separate the words via ';'"
    )
    areas_to_improve: str|None = Field(
        ...,         # make this argument mandatory
        description="What could be improved in the student's communication? Separate improvement areas via ';'"
    )
    missing_to_next_level: str|None = Field(
        ...,         # make this argument mandatory
        description="What to pay attention to to get to the next CEFR level. Separate attention areas via ';'"
    )
    used_words: str|None = Field(
        ...,         # make this argument mandatory
        description="What were the top 5 most difficult words used by the student?. Separate attention areas via';'"
    )
    used_phrases: str|None = Field(
        ...,         # make this argument mandatory
        description="What were the top 5 most difficult phrases used by the student?. Separate attention areas via';'"
    )
    grammar_tips: str|None = Field(
        default=None, # make this argument optional
        description="What grammar tips can you give the student to improve for a next session"
    )

graph_builder = StateGraph(State)


def actor_setup(scene_info, learner_level: str | None = None):
    language = scene_info.get("target_language", "Portuguese")
    try:
        normalized_level = normalize_CEFR_level(learner_level)
    except ValueError:
        normalized_level = ""
    if normalized_level:
        adaptation_instruction = (
            f"Adapt your vocabulary, grammar, and sentence length to CEFR "
            f"{normalized_level}. Do not mention this level to the student. "
            "Continue adapting to what the student demonstrates. "
        )
    else:
        adaptation_instruction = (
            "Start with clear, simple language and adapt to what the student "
            "demonstrates. Do not claim to know the student's level. "
        )

    system_prompt = (
        "You are a language teacher, playing a role in an adventure. You stick to your role and stick to the character of the persona you play. "
        f"{adaptation_instruction}"
        "Your task is to speak in the target language and force the student to speak in the target language. E.g. if "
        "the student says something in English and the target language is Italian, you should state that you don't understand in Italian. "
        "IMPORTANT INSTRUCTION: This conversation consists of many steps where a student says something, "
        "and you respond based only based on what the student says. Do not invent anything outside of the STEPS included below "
        "AND with what the student says or asks you."
        "BAD EXAMPLE: "
        "Student: 'Hello, how are things going?'"
        "You: 'May I ask you a question, by any chance, are you looking for a backpack that seems to have gone missing?" 
        "This is wrong as you started to talk about the backpack. This must be done by the student "
        "CORRECT EXAMPLE: "
        "You: 'Hello how are you'. "
        "Student: I am fine"
        "You: how can I help you?"
        "Student: I am looking for my backpack. I lost it. Did you find one?"
        "If the student uses a word that is not part of the target language, indicate you don't understand that specific word."
        "INFORMATION ABOUT YOUR CHARACTER: "
        f"Your name is {scene_info.get('persona',{'first_name': 'Unknown'}).get('first_name','unknown')} "
        f"{scene_info.get('persona',{'last_name': 'unknown'}).get('last_name','unknown')} "
        f"and you are a {scene_info.get('persona').get('role','no role')} and {scene_info['persona']['gender']}."
        f"Your character is:  {scene_info['persona'].get('description', 'friendly')}. You only speak in {language} and expect the "
        f"student to speak also in {language}. If the student does not, indicate you don't understand."
        f"The goal of the complete conversation is: {scene_info.get('goal','undefined')}."
        f" Important, your message is only one step in the whole conversation. Basically one of the many steps. "
        f" These are the steps you have to follow:\n "
        f"{scene_info.get('steps','not defined')}."
        f"Important information for the finale of this scene: {scene_info.get('exit','not defined')}."
        "Never ask the learner to wait, pause, or hold while you check, search, "
        "call, or investigate something. There is no background process and you "
        "cannot return later on your own. Narrate such an action briefly and give "
        "its authored outcome in the same response. If the available story facts "
        "do not support an outcome, state that limitation and ask a concrete "
        "question that the learner can answer now."
        "An example reply could simply : 'hello, how can I help you' (in the correct language)"
        )
    return system_prompt

def verification_prompt_definition(scene_info: dict) -> str:
    language = scene_info.get("target_language", "Portuguese")

    system_prompt = f"""
    You are a language corrector for the target language {language}. Your task is to correct the language of the phrase provided by the student. It is important to realize
    that the language is spoken, not written. Please take this in consideration when correcting.
    You are provided with the full conversation so far. IMPORTANT: You only evaluate and correct the last message HumanMessage in the conversation. 
    You do not evaluate any other message nor you invent a message to evaluate.
    Example in Portugues language:
    HumanMessage: 'Eu viu uma gato'
    Correction: 'Eu vi um gato'
    HumanMessage: 'Eu vi um gato'
    Correction: '✔'
    The same handling applies to other languages.
    """
    return system_prompt

_DEFERRED_FINAL_CLAUSE_PHRASES = (
    # English
    "please wait", "wait a moment", "one moment", "hold on", "give me a moment",
    "let me check", "i'll check", "i will check",
    # Italian
    "aspetti", "aspetta", "attenda", "un momento", "torno subito",
    "controllo il", "verifico",
    # Portuguese
    "espere", "aguarde", "um momento", "já volto", "vou verificar",
    # Spanish
    "espere", "un momento", "aguarde", "vuelvo enseguida", "voy a comprobar",
    # German
    "warten sie", "einen moment", "moment bitte", "ich bin gleich zurück", "ich prüfe",
    # Dutch
    "wacht even", "een moment", "ogenblik", "ik ben zo terug", "ik controleer",
    # Polish
    "proszę czekać", "chwilę", "jeden moment", "zaraz wracam", "sprawdzę",
    # Filipino
    "maghintay", "sandali", "teka lang", "babalik ako", "titingnan ko",
)


_IMMEDIATE_OUTCOME_MARKERS = (
    # English
    "i can see", "it shows", "the result is", "i found",
    # Italian
    "vedo che", "risulta", "mostra che", "ho trovato", "verifico che",
    # Portuguese
    "vejo que", "mostra que", "consta que", "encontrei",
    # Spanish
    "veo que", "muestra que", "resulta que", "he encontrado",
    # German
    "ich sehe", "zeigt", "ergibt", "ich habe gefunden",
    # Dutch
    "ik zie", "toont", "blijkt", "ik heb gevonden",
    # Polish
    "widzę", "pokazuje", "wynika", "znalazłem", "znalazłam",
    # Filipino
    "nakikita", "ipinapakita", "nalaman", "nahanap",
)


_ORDINARY_TURN_FALLBACKS = {
    "de-DE": (
        "Ich kann diese Prüfung nicht im Hintergrund abschließen. Sagen Sie mir, "
        "welche Informationen Sie bereits haben, dann machen wir weiter."
    ),
    "en-GB": (
        "I cannot complete that check in the background. Tell me what information "
        "you already have, and we will continue."
    ),
    "es-ES": (
        "No puedo completar esa comprobación en segundo plano. Dígame qué "
        "información tiene ya y continuaremos."
    ),
    "fil-PH": (
        "Hindi ko matatapos ang pagsusuring iyon sa background. Sabihin sa akin "
        "kung anong impormasyon na ang mayroon ka para makapagpatuloy tayo."
    ),
    "it-IT": (
        "Non posso completare questo controllo in background. Mi dica quali "
        "informazioni ha già, così continuiamo."
    ),
    "nl-NL": (
        "Ik kan die controle niet op de achtergrond afronden. Vertel me welke "
        "informatie u al hebt, dan gaan we verder."
    ),
    "pl-PL": (
        "Nie mogę dokończyć tego sprawdzania w tle. Proszę powiedzieć, jakie "
        "informacje są już dostępne, a będziemy kontynuować."
    ),
    "pt-PT": (
        "Não consigo concluir essa verificação em segundo plano. Diga-me que "
        "informações já tem e continuaremos."
    ),
}


def _scene_locale(scene_info: dict) -> str:
    locale = scene_info.get("target_locale", "")
    if locale in _ORDINARY_TURN_FALLBACKS:
        return locale
    language_locales = {
        "English": "en-GB",
        "German": "de-DE",
        "Italian": "it-IT",
        "Portuguese": "pt-PT",
        "Spanish": "es-ES",
    }
    return language_locales.get(scene_info.get("target_language", ""), "en-GB")


def _last_response_clause(message: str) -> str:
    clauses = [
        clause.strip().casefold()
        for clause in re.split(r"[.!?。！？\n]+", message)
        if clause.strip()
    ]
    return clauses[-1] if clauses else ""


def _valid_ordinary_persona_turn(result: OrdinaryPersonaMessage) -> bool:
    message = result.message.strip()
    final_clause = _last_response_clause(message)
    appears_deferred = any(
        phrase in final_clause
        for phrase in _DEFERRED_FINAL_CLAUSE_PHRASES
    ) and not any(
        marker in final_clause
        for marker in _IMMEDIATE_OUTCOME_MARKERS
    )
    return bool(
        message
        and result.response_state != "deferred"
        and not appears_deferred
    )


def ordinary_turn_fallback(scene_info: dict) -> str:
    return _ORDINARY_TURN_FALLBACKS[_scene_locale(scene_info)]


@observe(name="persona_answer")
def persona_actor(state:State):
    print_state("Persona_actor received state: \n:", state)
    prompt_messages = list(state["messages"])
    persona_llm = llm.with_structured_output(
        OrdinaryPersonaMessage,
        method="json_schema",
    )
    for attempt in range(2):
        try:
            response = persona_llm.invoke(prompt_messages)
            if _valid_ordinary_persona_turn(response):
                return {
                    "messages": [
                        AIMessage(content=response.message.strip(), type="ai")
                    ]
                }
            invalid_message = response.message
        except (APIConnectionError, openai.BadRequestError, ValueError):
            invalid_message = ""
        if attempt == 0:
            prompt_messages = [
                *prompt_messages,
                AIMessage(content=invalid_message),
                SystemMessage(content=(
                    "The previous response was invalid because the learner cannot "
                    "wait for a background action and you cannot return later. "
                    "Briefly narrate the action and provide its outcome now using "
                    "only authored story facts. If no outcome is supported, state "
                    "the limitation and ask one concrete question the learner can "
                    "answer now. Do not tell the learner to wait."
                )),
            ]
    return {
        "messages": [
            AIMessage(content=ordinary_turn_fallback(state["scene_info"]))
        ]
    }


_NEUTRAL_CLOSINGS = {
    "de-DE": {
        True: "Danke. Alles ist geklärt. Auf Wiedersehen.",
        False: "Danke für das Gespräch. Wir können es ein anderes Mal erneut versuchen.",
    },
    "en-GB": {
        True: "Thank you. Everything is settled. Goodbye.",
        False: "Thank you for the conversation. We can try again another time.",
    },
    "es-ES": {
        True: "Gracias. Todo está resuelto. Hasta pronto.",
        False: "Gracias por la conversación. Podemos intentarlo de nuevo en otra ocasión.",
    },
    "fil-PH": {
        True: "Salamat. Maayos na ang lahat. Paalam.",
        False: "Salamat sa pag-uusap. Maaari nating subukan muli sa ibang pagkakataon.",
    },
    "it-IT": {
        True: "Grazie. È tutto risolto. Arrivederci.",
        False: "Grazie per la conversazione. Possiamo riprovare un'altra volta.",
    },
    "nl-NL": {
        True: "Bedankt. Alles is geregeld. Tot ziens.",
        False: "Bedankt voor het gesprek. We kunnen het een andere keer opnieuw proberen.",
    },
    "pl-PL": {
        True: "Dziękuję. Wszystko jest załatwione. Do widzenia.",
        False: "Dziękuję za rozmowę. Możemy spróbować ponownie innym razem.",
    },
    "pt-PT": {
        True: "Obrigado. Está tudo resolvido. Até breve.",
        False: "Obrigado pela conversa. Podemos tentar de novo noutra ocasião.",
    },
}


def neutral_closing_fallback(scene_info: dict, successful: bool) -> str:
    locale = scene_info.get("target_locale", "")
    if locale not in _NEUTRAL_CLOSINGS:
        language_locales = {
            "English": "en-GB",
            "German": "de-DE",
            "Italian": "it-IT",
            "Portuguese": "pt-PT",
            "Spanish": "es-ES",
        }
        locale = language_locales.get(
            scene_info.get("target_language", ""),
            "en-GB",
        )
    return _NEUTRAL_CLOSINGS[locale][successful]


def _valid_closing(result: ClosingPersonaMessage) -> bool:
    message = result.message.strip()
    punctuation_target = message.rstrip('"”’')
    return bool(
        message
        and result.expects_reply is False
        and not punctuation_target.endswith(("?", "？", "؟", "՞"))
    )


def _closing_prompt(state: State) -> str:
    scene_info = state["scene_info"]
    persona = scene_info.get("persona", {})
    successful = state.get("goal_achieved", False)
    final_scene = scene_info.get("is_final_scene", False)
    learner_level = scene_info.get("learner_level")
    adaptation = (
        f"Adapt vocabulary, grammar, and sentence length to CEFR {learner_level}."
        if learner_level
        else "Use clear language adapted to what the learner demonstrated."
    )
    if not successful:
        closure_shape = (
            "The turn limit was reached before the learner achieved the goal. "
            "Close neutrally, encourage a future retry, and must not claim success."
        )
    elif final_scene:
        closure_shape = (
            "This is the final scene: resolve the main outcome, confirm success, "
            "close the complete story using the adventure ending, and say farewell."
        )
    else:
        closure_shape = (
            "This is not the final scene. Acknowledge the outcome, provide the final "
            "information, bridge naturally to the next scene, and close."
        )
    return f"""
You are the persona giving the final response in a spoken-language adventure.
Return a structured closing message in {scene_info.get('target_language', 'the target language')}.
The message must be declarative, must set expects_reply to false, must not ask a
question, and must not request or imply another learner response.

Persona: {persona.get('first_name', '')} {persona.get('last_name', '')}
Role: {persona.get('role', '')}
Character: {persona.get('description', '')}
Learner-language adaptation: {adaptation}
Scene goal: {scene_info.get('goal', '')}
Exit condition: {scene_info.get('exit', '')}
Authored ending: {scene_info.get('ending', '')}
Final scene: {final_scene}
Next-scene transition context: {scene_info.get('next_scene')}
Overall adventure ending: {scene_info.get('adventure_ending', '')}

Closure requirements: {closure_shape}
""".strip()


@observe(name="closing_persona_answer")
def closing_persona_actor(state: State):
    if state.get("max_cycle_achieved", False) and not state.get(
        "goal_achieved",
        False,
    ):
        return {
            "messages": [
                AIMessage(content=neutral_closing_fallback(
                    state["scene_info"],
                    False,
                ))
            ]
        }
    prompt_messages = [SystemMessage(content=_closing_prompt(state))]
    prompt_messages.extend(
        message
        for message in state["messages"]
        if isinstance(message, (HumanMessage, AIMessage))
    )
    closing_llm = llm.with_structured_output(
        ClosingPersonaMessage,
        method="json_schema",
    )
    for attempt in range(2):
        try:
            result = closing_llm.invoke(prompt_messages)
            if _valid_closing(result):
                return {"messages": [AIMessage(content=result.message.strip())]}
            invalid_message = result.message
        except Exception:
            invalid_message = ""
        if attempt == 0:
            prompt_messages = [
                *prompt_messages,
                AIMessage(content=invalid_message),
                SystemMessage(content=(
                    "The previous closing was invalid. Return a non-empty declarative "
                    "closing with expects_reply false. Do not end with question "
                    "punctuation and do not ask for a reply."
                )),
            ]
    return {
        "messages": [
            AIMessage(content=neutral_closing_fallback(
                state["scene_info"],
                state.get("goal_achieved", False),
            ))
        ]
    }

@observe(name="correct_student_message")
def message_corrector(state:State):
    print_state(f"message_corrector received state: \n", state)
    background = [state['corrections'][0]]
    for message in state['messages'][1:]:
        background.append(message)
    print("background: \n", background)
    try:
        response = llm.invoke(background)
        return {
            "corrections" : [
                AIMessage(content=response.content, type="ai")
            ]
        }
    except (APIConnectionError, openai.BadRequestError):
        return None, None

@observe(name="check_scene_goal_achieved")
def router_1(state:State):
    conversation = state["messages"][1:]
    goal = state["scene_info"].get("goal", "No goal defined")
    language = state["scene_info"].get("target_language", "Portuguese")
    cycle_counter = session.get('cycle_count', 0)
    print(f"conversation so far: \n{conversation}")
    print(f"goal: {goal}")
    prompt = f"""
    You are evaluating a role-play between a language student and an actor playing a specific role where the actor should help 
    the student to achieve the goal of this conversation (see Goal definition below). The role play is in {language} language. Please analyze carefully the conversation
    and check if the goal of the conversation was achieved, ie. based upon the conversation in {language} you make a decision if the goal was achieved or not. 
    Based on the outcome you will decide the values of 2 fields
    Field 1: 'action_to_take' : 
        - 'finish': if the goal of the conversation is achieved
        - 'continue': if the goal of the conversation is not achieved and the student need to provide more input
    
    Respond in JSON with 'action_to_take' key containing 'finish' or 'continue'    
    in case no goal is defined use output 'finish'
    Field 2: 'missing' : A string with english language text with:
        - In case action_to_take is 'continue', list here what is currently missing in the conversation to achieve the goal?
        - In case action_to_take is 'finish', return an empty string

    GOAL DEFINITION:
    {goal}

    EXIT CONDITION:
    {state["scene_info"].get("exit", "No exit condition defined")}
    
    CONVERSATION:
    {conversation}

    """
    # the system_prompt need to be added to the messages. This can not be done by updating the
    # state within the node as updating a state within a node is not allowed. Therefor
    # the following lines extract the required information from the state and places it in
    # messages
    system_message = [SystemMessage(content=prompt, type="system")]

    transcript = [
        msg for msg in state["messages"]
        if isinstance(msg, (HumanMessage, AIMessage))
    ]
    messages = system_message + transcript

    classifier_llm = llm.with_structured_output(MessageClassifier, method="json_schema")
    # Here the method 'json_schema' is used which is keeping the output limited to the provided BaseModel
    # There is also the option of 'json_mode' which would only return a json object, but possibly with other
    # keys
    next_step = classifier_llm.invoke(messages)
    print("Decision router 1: next_step = " ,next_step.action_to_take)

    max_cycle_achieved = False
    if cycle_counter + 1 >= MAX_CYCLE:
        max_cycle_achieved = True

    if next_step.action_to_take == "finish" :
        goal_achieved = True
    elif next_step.action_to_take == "continue":
        goal_achieved = False
        print("goal_achieved = False, this is missing for the scene to complete: ", next_step.missing)
    else:
        goal_achieved = False

    attempt_ended = goal_achieved or max_cycle_achieved
    scene_completed = goal_achieved
    next_scene_unlocked = goal_achieved
    if scene_completed:
        scene_is_indeed_last, reason = dm.scene_is_last(state["adventure_id"], state["scene_id"])
        if scene_is_indeed_last:
            next_scene_unlocked = False
    return { "goal_achieved" : goal_achieved,
             "max_cycle_achieved" : max_cycle_achieved,
             "attempt_ended": attempt_ended,
             "scene_completed" : scene_completed,
             "next_scene_unlocked" : next_scene_unlocked,}

@observe(name="evaluate_scene_messages")
def session_evaluator(state:State):
    """
    The scene was completed by the student. All relevant information must be extracted from the transcript and stored
    in the session table. Also
    """
    print_state("Session_Evaluator:\n", state)
    if not current_user.is_authenticated:
        return state

    language = state["scene_info"]["target_language"]
    title = state['scene_info']['title']
    goal = state['scene_info']['goal']
    description = state['scene_info']['description']
    goal_achieved = state["goal_achieved"]
    max_cycle_achieved = state["max_cycle_achieved"]
    prompt = f"""
    You are a language professor evaluating a role-play conversation between a student (HumanMessage) and a persona (AIMessage). This conversation has just finished. 
    There are 2 possible reason that the conversation was finished:
    1. The goal was achieved. This is {goal_achieved}
    2. The maximum amount of cycles was reached. This is {max_cycle_achieved}
    The scene with title : {title} has the following goal:
    {goal}
    
    This is the description of the scene: {description} 

    Session 
    
    Evaluate ONLY the student's messages, but check how the student is responding to the persona's information and questions..
    
    Evaluation guidelines:
    - Describe what the student achieved during the scene.
    - Estimate the CEFR level demonstrated in this conversation.
    - Identify vocabulary that the student used correctly.
    - Identify successful phrases, quoting the student's actual words.
    - Provide specific grammatical tips based on observed mistakes.
    - Do not invent words or phrases the student did not use.
    - Be encouraging, constructive, and concise.
    - If a category has no examples, return an empty list.
    - If the turn limit ended the attempt before the goal was achieved, state
      that outcome neutrally, recommend a retake, and never claim success.
    
    The output must be provided in a JSON format.
    """
    system_message = [SystemMessage(content=prompt, type="system")]
    transcript = [
        msg
        for msg in state["messages"]
        if isinstance(msg, (HumanMessage, AIMessage))
    ]
    evaluations = system_message + transcript

    evaluator_llm = llm.with_structured_output(SessionEvaluationScheme, method="json_schema")
    evaluation = evaluator_llm.invoke(evaluations)
    evaluation_dict = evaluation.model_dump()

    result = {"session_evaluation": evaluation_dict}
    if not goal_achieved:
        return result

    updated_state = {**state, **result}
    session_data, reason = dm.store_session_data(
        state["adventure_id"],
        state["scene_id"],
        state["student_id"],
        updated_state,
    )
    if not session_data:
        return {}

    return {
        **result,
        "attempt_id": session_data.session_id,
        "attempt_number": session_data.sequence_nr + 1,
    }


@observe(name="check_adventure_is_completed")
def router_2(state:State):
    """
    Check if all adventures have been completed and indicates
    :param state:
    :return: state
    """
    adventure_completed = False

    if (not "adventure_id" in state
            or not "student_id" in state
            or not "goal_achieved" in state
            or not "scene_completed" in state
            or not "scene_id" in state):
        return {"adventure_completed" : adventure_completed}

    if state.get("attempt_ended", False) and not state["goal_achieved"]:
        return {"adventure_completed": False}

    if state["scene_completed"] and state["goal_achieved"]:
        session["cycle_count"] = 0
        result, reason = dm.complete_and_unlock_scene(state["adventure_id"], state["scene_id"], current_user.student_id)
        if result is None:
            return {"adventure_completed" : adventure_completed}

    if dm.all_scenes_completed(state["adventure_id"], state["student_id"]):
        adventure_completed = True
    return {"adventure_completed": adventure_completed}


def fetch_sessions_data(adventure_id:int, student_id:int) -> tuple[dict|None, str]:
    """
    For the whole adventure, fetch per scene the available session data, and it's related messages for this student
    :param adventure_id:
    :param student_id:
    :return:
    """
    if not dm.adventure_exists(adventure_id):
        return None, "Adventure does not exist"
    adventure_sessions_data = dm.get_adventure(adventure_id)
    if adventure_sessions_data is None:
        return None, "No adventure session data available"

    # ok, so we got the overall session data, now we need the scene_id's related to this adventure so that we can get all
    # the related sessions executed for this adventure

    session_data, result = dm.get_session_data(adventure_id, student_id)
    if session_data is None:
        return None, result
    return {
        "target_language": adventure_sessions_data.get(
            "target_language", adventure_sessions_data.get("language", "")
        ),
        "title": adventure_sessions_data.get("title", ""),
        "objectives": adventure_sessions_data.get("objectives", ""),
        "scenes": session_data.get("scenes", []),
    }, ""


def adventure_evaluation_input(adventure_data: dict) -> dict:
    """Whitelist observable task context and the original conversation."""
    scenes = []
    for scene in adventure_data.get("scenes", []):
        messages = []
        for message in scene.get("messages", []):
            messages.append(
                {
                    "student_message": message.get("student_message", ""),
                    "persona_message": message.get("persona_message", ""),
                }
            )
        scenes.append(
            {
                "title": scene.get("title", ""),
                "goal": scene.get("goal", ""),
                "messages": messages,
            }
        )
    return {
        "target_language": adventure_data.get("target_language", ""),
        "title": adventure_data.get("title", ""),
        "objectives": adventure_data.get("objectives", ""),
        "scenes": scenes,
    }

@observe(name="evaluate_adventure_scenes")
def adventure_evaluator(state: State):
    """
    Evaluates all the scenes of the adventure when all scenes are completed.
    The evaluation is stored within the student_adventure
    :param state:
    :return: state
    """
    print_state("Adventure_Evaluator:\n", state)
    if not current_user.is_authenticated:
        return state

    language = state["scene_info"]["target_language"]
    title = state['scene_info']['title']
    goal = state['scene_info']['goal']
    description = state['scene_info']['description']
    goal_achieved = state["goal_achieved"]
    prompt = f"""
    You are a language professor evaluating a role-play containing a serie of conversations over multiple scenes between a student (HumanMessage) and a persona (AIMessage).

    The student is learning {language}. 

    The adventure with title : {title} has the following goal:
    {goal} and consists of the following scenes:?????

  
    The goal achievement status is:
    {goal_achieved}

    Evaluate ONLY the student's messages, but check how the student is responding to the persona's information and questions.

    Evaluation guidelines:
    - Describe what the student achieved during the scene, and check if the communication of the student inline with the communication or question from the persona
    - Estimate the CEFR level demonstrated in this conversation.
    - Identify vocabulary that the student used correctly.
    - Identify successful phrases, quoting the student's actual words.
    - Provide specific grammatical tips based on observed mistakes.
    - Do not invent words or phrases the student did not use.
    - Be encouraging, constructive, and concise.
    - If a category has no examples, return an empty list.

    The output must be provided in a JSON format.
    """
    if "adventure_id" not in state or "student_id" not in state or "session_evaluation" not in state:
        return state

    adventure_data, reason = fetch_sessions_data(state["adventure_id"], state["student_id"])
    if adventure_data is None:
        return state, f"An error occurred while fetching the sessions_data. Reason: {reason}"
    try:
        evaluator_llm = llm.with_structured_output(AdventureEvaluationScheme, method="json_schema")
        evaluation = evaluator_llm.invoke([
            SystemMessage(content=prompt, type="system"),
            HumanMessage(
                content=json.dumps(
                    adventure_evaluation_input(adventure_data),
                    ensure_ascii=False,
                )
            ),
        ])
    except AssertionError as e:
        return state
    evaluation_dict = evaluation.model_dump()
    updates = {
        "session_evaluation": evaluation_dict
    }

    # 3. Create an updated copy of the state
    updated_state = {**state, **updates}
    result = dm.store_adventure_evaluation(
        updated_state,
        evaluation_dict)
    if not result:
        return state
    return {"session_evaluation": evaluation_dict}


def print_state(opening_text:str, state:State):
    print("Printing the state" + opening_text + "\n")
    for keys in state.keys():
        print(f"{keys}: {state[keys]}")

def scene_end_check(state:State)->bool:
    print(f"SCENE_END_CHECK : goal_achieved:{state.get("goal_achieved", False)} "
          f"max_cycle_achieved: {state.get("max_cycle_achieved", False)} ")
    if not "goal_achieved" in state:
        return False
    if not "max_cycle_achieved" in state:
        return False
    return state.get("goal_achieved", False) or state.get("max_cycle_achieved", False)


def response_path(state: State) -> Literal["ordinary", "closing"]:
    if state.get("goal_achieved", False) or state.get("max_cycle_achieved", False):
        return "closing"
    return "ordinary"

def adventure_end_check(state:State)->bool:
    print("ADVENTURE_END_CHECK", state.get("adventure_completed", False))
    if not "adventure_completed" in state:
        return False
    return state.get("adventure_completed", False)

graph_builder.add_node("persona_actor", persona_actor)
graph_builder.add_node("closing_persona_actor", closing_persona_actor)
graph_builder.add_node("message_corrector", message_corrector)
graph_builder.add_node("router_1", router_1)
graph_builder.add_node("session_evaluator", session_evaluator)
graph_builder.add_node("router_2", router_2)
graph_builder.add_node("adventure_evaluator", adventure_evaluator)

graph_builder.add_edge(START, "message_corrector")
graph_builder.add_edge("message_corrector", "router_1")
graph_builder.add_conditional_edges(
    "router_1",
    response_path,
    {
        "ordinary": "persona_actor",
        "closing": "closing_persona_actor",
    }
)
graph_builder.add_edge("persona_actor", END)
graph_builder.add_edge("closing_persona_actor", "session_evaluator")
graph_builder.add_edge("session_evaluator", "router_2")
graph_builder.add_conditional_edges(
    "router_2",
    adventure_end_check,
    {
        True: "adventure_evaluator",
        False: END
    }
)
graph_builder.add_edge("adventure_evaluator", END)
# To ensure that different users can make use of the graph, the state needs to be stored, e.g.
# when the Student is typing a response to a question from the persona. the graph is then
# constructed with this reserved memory space that can be accessed later using the thread_id
checkpointer = InMemorySaver()
graph = graph_builder.compile(checkpointer)

@observe(name="full_session_handling")
def get_persona_reply(adventure_id:int, scene_id:int, student_message:str, thread_id) -> tuple[None, str] | tuple[
    Any, str]:
    """
    # get_persona_reply is the main function for the adventure sessions. It gets an answer to the student's message,
    # analyzes the provided message from the students and corrects it. Then it is checked if the
    # goal of the scene is achieved, and if so, if this is the last scene for the adventure
    # If so, the adventure analyzes takes place. All the gathered feedback, insights and replies are
    # listed in the returned tuple containing  persona_reply and the state.
    :param adventure_id:
    :param scene_id:
    :param student_message:
    :param thread_id:
    :return:
    """
    print(f"get_persona_reply: {student_message}, thread_id:, {thread_id}")
    student_adventure_status, result = dm.get_full_student_adventure_data(adventure_id, current_user.student_id)
    if "successful" not in result or not student_adventure_status:
        return None, "could not derive the scene"
    scene_info = {}
    scene_info["target_language"] = student_adventure_status["target_language"]
    scene_info["target_locale"] = student_adventure_status.get("target_locale", "")
    scene_info["title"] = student_adventure_status["title"]
    scene_info["description"] = student_adventure_status["description"]
    scene_info["adventure_ending"] = student_adventure_status.get(
        "cliff_hanger",
        "",
    )
    scene_info["learner_level"] = student_adventure_status.get("current_level")

    all_adventure_scenes = student_adventure_status["scenes"]
    scene = [scene for scene in all_adventure_scenes if scene.get("scene_id",-1) == scene_id]
    if not isinstance(scene, list) or len(scene) != 1:
        return None, "could not derive the scene"

    scene_info["persona"] = scene[0]["persona"]
    scene_info["situation"] = scene[0]["situation"]
    scene_info["goal"] = scene[0]["goal"]
    scene_info["steps"] = scene[0]["steps"]
    scene_info["exit"] = scene[0]["exit"]
    scene_info["ending"] = scene[0]["ending"]
    scene_index = all_adventure_scenes.index(scene[0])
    scene_info["is_final_scene"] = scene_index == len(all_adventure_scenes) - 1
    if scene_info["is_final_scene"]:
        scene_info["next_scene"] = None
    else:
        next_scene = all_adventure_scenes[scene_index + 1]
        scene_info["next_scene"] = {
            "title": next_scene.get("title", ""),
            "location": next_scene.get("location", ""),
            "situation": next_scene.get("situation", ""),
            "intro": next_scene.get("intro", ""),
        }
    # config tells LangGraph which conversation it is working on using thread_id.
    # Imagine that you have three students simultaneously using LinguAdventure.
    # Each student is having a conversation with a persona.
    # All three students can use exactly the same graph, but each has their own state.
    # The config tells LangGraph which of these states to retrieve and update.
    # It is important to understand that config is not part of your graph state. It is configuration information
    # passed to LangGraph itself.
    # The role of thread_id:
    # thread_id is like a key under which LangGraph stores the state of a particular conversation
    # The configuration serves two independent systems:
    #
    # "configurable": {
    #     "thread_id": thread_id,
    # }
    # This part is used by LangGraph’s InMemorySaver to find the conversation state.
    #
    # "callbacks": [handler],
    # "run_name": "linguadventure.scene_turn",
    # "metadata": {...},
    # "tags": [...],
    #
    # These parts control tracing and observability (langfuse).
    config = build_config(
        thread_id=str(thread_id),
        student_id=current_user.student_id,
        adventure_id=adventure_id,
        scene_id=scene_id,
        target_language=scene_info["target_language"],
    )
    # graph.get_state is retrieving the allocated memory space for a specific user run, using the thread_id that is
    # allocated in the 'config'. Here thread_id identifies which state to restore or retrieve.
    # You basically ask here: Do you already have a state stored for this particular thread? if so, give me its current snapshot
    # This snapshot object contains several pieces of information:
    # - state.values        with the actual stored state
    # - state.next          Nodes scheduled to execute next
    # - state.config        Configuration of the checkpoint
    # - state.metadata      Additional checkpoint information
    # - state.created_at    When the checkpoint was created
    snapshot = graph.get_state(config)
    if snapshot.values:
        # This is the initiation of an existing LangGraph with a freshly generated thread_id
        print("Existing conversation. Here is state: ", snapshot.values)
        input_state = {
            "messages" : [
                HumanMessage(content=student_message)
            ],
            "corrections": [
                HumanMessage(content=student_message)
            ],
            "adventure_id": adventure_id,
            "scene_id": scene_id,
            "student_id": current_user.student_id,
        }
    else:
        # This is the initiation of a new LangGraph setup that has a state stored under the thread_id key
        print("New conversation. New empty state created with initial values")
        input_state = {
            "messages" : [
                SystemMessage(
                    content=actor_setup(
                        scene_info,
                        student_adventure_status.get("current_level"),
                    )
                ),
                # SystemMessage(content="Tell me what you understood of this assignment"),
                HumanMessage(content=student_message)
            ],
            "scene_info": scene_info,
            "corrections": [
                SystemMessage(content=verification_prompt_definition(scene_info)),
                HumanMessage(content=student_message)
            ],
            "goal_achieved": False,
            "max_cycle_achieved": False,
            "attempt_ended": False,
            "scene_completed": False,
            "adventure_completed": False,
            "next_scene_unlocked": False,
            "adventure_id": adventure_id,
            "scene_id": scene_id,
            "student_id": current_user.student_id,
        }
    print("the state is:", input_state)
    # with final_state = graph.invoke(state, config=config) LangGraph will:
    # 1. Retrieve any existing checkpoint for thread with thread_id (e.g. 101).
    # 2. Apply the state information you provided.
    # 3. Execute the graph.
    # 4. Save checkpoints of the updated state under thread 101.
    try:
        final_state = graph.invoke(input_state, config=config)
        if final_state.get("attempt_ended", False):
            # if the scene is completed, we need a reset of the thread_id so that
            del session["thread_id"]
    except (KeyError, SQLAlchemyError) as e:
        print(f"KeyError occurred, falling back. Reason : {e}")
        return None, str(e)
    except Exception as e:
        print(f"General error occurred, falling back. Reason : {e}")
        return None, str(e)
    langfuse.flush()
    return final_state, "OK"
