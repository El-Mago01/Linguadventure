# Langfuse and `CallbackHandler` in LinguAdventure

This guide explains how LinguAdventure sends information about its LangGraph runs to Langfuse. It is written for someone who understands basic Python but does not need to be an expert in LangChain, LangGraph, or observability.

The examples reflect the current implementation in `src/play/session.py` and
the locked Langfuse Python SDK 3.15.0.

## 1. What problem does Langfuse solve?

An AI request is often more complicated than one call to a language model. One student message in LinguAdventure can cause several operations:

1. The persona produces an answer.
2. Another model checks the student's language.
3. Another model decides whether the scene goal was achieved.
4. If the scene is complete, the conversation is evaluated.
5. If the adventure is complete, the whole adventure may be evaluated.

If something goes wrong, application logs alone do not always make it easy to answer questions such as:

- Which model call failed?
- What input did that model call receive?
- How long did every step take?
- How many tokens were used?
- Which student, adventure, or scene did the run belong to?
- Did the graph take the expected route?

Langfuse provides a structured record of these operations. This is called **observability**. It is similar to a flight recorder: it does not fly the aircraft, but it records what happened so that the flight can be inspected later.

Langfuse does not replace the application database, LangGraph state, or normal application logging.

## 2. Important terms

### Trace

A trace represents one complete operation from an observability point of view. In LinguAdventure, one call to `graph.invoke()` for one student turn is intended to be one trace.

Example:

```text
Student: "Onde está a minha mochila?"
    ↓
One graph invocation
    ↓
One Langfuse trace
```

### Observation

An observation is one step inside a trace. A trace can contain nested observations for the graph, nodes, model calls, tools, or ordinary Python functions.

For example:

```text
linguadventure.scene_turn
├── persona_actor
│   └── model generation
├── message_corrector
│   └── model generation
└── router_1
    └── model generation
```

### Generation

A generation is an observation representing a language-model call. It can contain information such as:

- the model name;
- the messages sent to the model;
- the model's answer;
- token usage;
- latency;
- errors.

### Session

A Langfuse session groups related traces. LinguAdventure uses the conversation's `thread_id` as the Langfuse session ID. This means that several student turns from the same conversation can be inspected together.

```text
Langfuse session: thread-abc
├── trace: student turn 1
├── trace: student turn 2
└── trace: student turn 3
```

This use of the word “session” is separate from the Flask `session` object and separate from any database session.

### User

The Langfuse user ID identifies the person or system that caused a trace. LinguAdventure uses a pseudonymous value such as `student-42` rather than a name or email address.

### Metadata

Metadata consists of small facts attached to a trace or observation. It helps with searching and filtering. Examples are the adventure ID, scene ID, target language, and application feature.

Metadata is not automatically sent to the language model. It is also not part of the LangGraph state.

## 3. What is `CallbackHandler`?

`CallbackHandler` is the bridge between LangChain/LangGraph and Langfuse:

```python
from langfuse.langchain import CallbackHandler

handler = CallbackHandler()
```

LangChain and LangGraph produce lifecycle events while they run. Examples include:

- a chain started;
- a chain finished;
- a chat model started;
- a model returned an answer;
- a tool started;
- a retriever finished;
- an error occurred.

The callback handler listens for these events and turns them into Langfuse observations. The main event pairs are:

| Start event | Finish event | What Langfuse records |
| --- | --- | --- |
| `on_chain_start` | `on_chain_end` | A chain, graph, or node observation |
| `on_chat_model_start` | `on_llm_end` | A model generation |
| `on_tool_start` | `on_tool_end` | A tool observation |
| `on_retriever_start` | `on_retriever_end` | A retrieval observation |
| Any start event | Corresponding error event | Failed observation and error information |

Internally, the handler keeps track of the relationship between run IDs. This is how it knows that a model generation belongs inside a particular graph node rather than being an unrelated operation.

Creating a handler does not start tracing by itself:

```python
handler = CallbackHandler()
```

The handler must be passed to an operation that emits callback events:

```python
result = graph.invoke(
    input_state,
    config={"callbacks": [handler]},
)
```

The `callbacks` value is a list because LangChain can notify more than one callback handler.

## 4. Langfuse configuration

The Langfuse client reads its connection information from environment variables:

```text
LANGFUSE_PUBLIC_KEY
LANGFUSE_SECRET_KEY
LANGFUSE_BASE_URL
```

These variables are loaded in `src/play/session.py` through `load_dotenv()`.

Never include the actual keys in source code, documentation, logs, or Git commits. The public and secret keys identify and authorize access to the Langfuse project.

`CallbackHandler()` obtains the shared Langfuse client internally. It is therefore not necessary to pass the secret key to every handler.

## 5. The purpose of `build_config()`

LinguAdventure uses `build_config()` to construct the configuration for one graph invocation:

```python
def build_config(
    thread_id: str,
    student_id: int,
    adventure_id: int,
    scene_id: int,
    target_language: str,
):
    return {
        "configurable": {
            "thread_id": thread_id,
        },
        "callbacks": [CallbackHandler()],
        "run_name": "linguadventure.scene_turn",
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
```

This dictionary is a LangChain/LangGraph runtime configuration. It is not the graph's conversation state.

### `configurable`

```python
"configurable": {
    "thread_id": thread_id,
}
```

This section is mainly used by the LangGraph checkpointer. `InMemorySaver` uses `thread_id` as the key for storing and finding the correct conversation state.

For example, students A and B can use the same compiled graph while keeping separate conversations:

```text
Compiled graph
├── thread-a → state belonging to student A's conversation
└── thread-b → state belonging to student B's conversation
```

### `callbacks`

```python
"callbacks": [CallbackHandler()]
```

This activates Langfuse tracing for the graph invocation. LangGraph passes the callback context through the graph so that nested node and model events can also be recorded.

### `run_name`

```python
"run_name": "linguadventure.scene_turn"
```

This gives the root LangChain/LangGraph run a stable, readable name. Without it, the displayed name may come from an internal class or graph name.

### Special Langfuse metadata

The installed callback handler recognizes several reserved metadata keys:

```python
"langfuse_trace_name": "linguadventure.scene_turn",
"langfuse_user_id": f"student-{student_id}",
"langfuse_session_id": thread_id,
```

They are converted into trace-level attributes:

| Metadata key | Purpose |
| --- | --- |
| `langfuse_trace_name` | Gives the trace a readable name |
| `langfuse_user_id` | Groups and filters traces by learner |
| `langfuse_session_id` | Groups several turns into one conversation |

These keys must contain strings. LinguAdventure therefore changes the numeric student ID into a string such as `student-42`.

### Normal metadata

```python
"adventure_id": adventure_id,
"scene_id": scene_id,
"target_language": target_language,
"feature": "scene_player",
"model_name": CONVERSATION_MODEL_NAME,
"model_purpose": "conversation_and_evaluation",
```

These fields provide business context. They make it possible to find, for example:

- all traces for scene 3;
- all Portuguese practice traces;
- all traces produced by the scene player;
- all traces for a particular adventure.

Metadata should be small and useful for filtering. Avoid storing secrets, passwords, access tokens, or unnecessary personal information.

### Tags

```python
"tags": ["linguadventure", "scene-player"]
```

Tags provide another way to categorize traces. They are useful for broad categories such as:

```text
development
production
scene-player
evaluation
experiment-v2
```

LinguAdventure uses one product tag and one feature tag. This makes it easier
to find all application traces or only scene-player traces.

## 6. How `build_config()` is used

Inside `get_persona_reply()`, the application first collects the information required by the config:

```python
config = build_config(
    thread_id=str(thread_id),
    student_id=current_user.student_id,
    adventure_id=adventure_id,
    scene_id=scene_id,
    target_language=scene_info["target_language"],
)
```

The same config is used when retrieving the existing graph state:

```python
snapshot = graph.get_state(config)
```

It is then passed to the actual graph execution:

```python
final_state = graph.invoke(input_state, config=config)
```

`graph.invoke()` is the important step for tracing. At this point LangGraph sees the handler and starts producing callback events.

The complete flow is:

```text
Flask PUT request
    ↓
get_persona_reply(...)
    ↓
build_config(...)
    ├── identifies the LangGraph thread
    ├── creates the CallbackHandler
    └── adds trace metadata and tags
    ↓
graph.get_state(config)
    ↓
graph.invoke(input_state, config=config)
    ↓
LangGraph emits lifecycle events
    ↓
CallbackHandler creates and updates Langfuse observations
    ↓
langfuse.flush()
```

## 7. State, config, and metadata are different

This distinction is important.

### Graph state

The state contains information used by graph nodes to do their work:

```python
input_state = {
    "messages": [...],
    "corrections": [...],
    "scene_info": scene_info,
    "goal_achieved": False,
    "adventure_id": adventure_id,
    "scene_id": scene_id,
    "student_id": current_user.student_id,
}
```

Nodes can read this information, and node results can update it.

### Runtime config

The config controls how LangGraph executes:

```python
config = {
    "configurable": {...},
    "callbacks": [...],
    "run_name": ...,
    "metadata": {...},
    "tags": [...],
}
```

It identifies the checkpoint thread and enables tracing. It is not merged into the graph state.

### Trace metadata

Metadata describes the run for observability. A node should not depend on Langfuse metadata to perform its main task. The application must continue to work even if tracing is disabled or temporarily unavailable.

## 8. What happens during one student turn?

Suppose student 42 sends a message while playing adventure 2, scene 5. The browser already has a conversation `thread_id` stored in the Flask session.

1. The route calls `get_persona_reply()`.
2. `get_persona_reply()` loads the scene information.
3. `build_config()` creates a new callback handler for this invocation.
4. The config identifies:
   - LangGraph thread: the current `thread_id`;
   - Langfuse user: `student-42`;
   - Langfuse session: the same `thread_id`;
   - adventure: 2;
   - scene: 5.
5. `graph.invoke()` starts the graph.
6. The callback handler receives the graph-start event and creates an observation.
7. As graph nodes and model calls run, the handler creates nested observations.
8. When operations finish, the handler adds outputs, timing, token usage, and completion status.
9. `langfuse.flush()` asks the SDK to send buffered events without waiting for a later automatic flush.
10. The next student message repeats this process with the same Langfuse session ID but a new trace.

The callback handler observes the run. It does not create the persona answer, correct the language, decide the graph route, or save the application's business data.

## 9. `@observe` and `CallbackHandler` together

LinguAdventure also uses Langfuse's `@observe` decorator:

```python
@observe(name="full_session_handling")
def get_persona_reply(...):
    ...

@observe(name="persona_answer")
def persona_actor(...):
    ...
```

The two mechanisms have different entry points:

- `CallbackHandler` automatically observes LangChain and LangGraph lifecycle events.
- `@observe` explicitly observes an ordinary Python function.

They can be used together. Because `get_persona_reply()` is decorated, the callback-generated graph observations can be nested within that wider function observation.

However, several graph-node functions are also decorated. The same logical operation may therefore appear in more than one layer:

```text
full_session_handling            ← @observe
└── linguadventure.scene_turn    ← CallbackHandler
    └── persona_actor            ← LangGraph callback event
        ├── persona_answer       ← @observe
        └── model generation     ← CallbackHandler
```

This is valid, but it can make a trace noisy. A future cleanup should decide which ordinary Python functions need explicit `@observe` spans and which are already sufficiently represented by the callback handler.

## 10. Why call `langfuse.flush()`?

The Langfuse SDK can send events in the background. This avoids making every application request wait for network communication.

At the end of `get_persona_reply()`, LinguAdventure calls:

```python
langfuse.flush()
```

This asks the SDK to send buffered tracing events immediately. It is especially useful in short-lived scripts and tests. In a long-running web application, automatic background sending normally also occurs, but explicitly flushing makes it easier to see a completed trace directly after a request.

Flushing can add some request latency. This trade-off can be reviewed if tracing affects response time.

## 11. What to inspect in Langfuse

When testing a student turn, inspect the following:

1. A trace was created.
2. The trace or graph run has a recognizable name.
3. The trace contains graph-node observations.
4. Model calls appear as generations.
5. Model input and output are present where expected.
6. Token and latency information is available.
7. The user ID resembles `student-<number>`.
8. The session ID matches the conversation `thread_id`.
9. `adventure_id`, `scene_id`, and `target_language` are present.
10. A second turn appears in the same Langfuse session.

The exact visual hierarchy can contain extra layers because the project currently combines `@observe` with the callback handler.

## 12. Troubleshooting

### No traces appear

Check:

- Are `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL` present?
- Does the application load the expected `.env` file?
- Is `CallbackHandler()` included in `config["callbacks"]`?
- Is that exact config passed to `graph.invoke()`?
- Can the application reach the configured Langfuse server?
- Are authentication or network errors present in the application log?

### The graph works, but Langfuse does not

This can happen because tracing is secondary to application execution. The handler generally reports tracing problems through logging rather than changing the model answer. Check the Langfuse SDK logs and network access.

### Metadata is missing

Confirm that the metadata is included in the config passed to the root `graph.invoke()` call. Reserved Langfuse keys must have the expected spelling and type.

For example, these values must be strings:

```python
"langfuse_user_id": "student-42",
"langfuse_session_id": "thread-abc",
"langfuse_trace_name": "linguadventure.scene_turn",
```

### Every turn appears in a different session

Verify that the same `thread_id` is reused for every turn in the same conversation. LinguAdventure stores it in the Flask session and deletes it when a scene is completed.

### The trace contains duplicate-looking operations

Check whether the operation is recorded once by `CallbackHandler` and once by `@observe`. This does not necessarily mean that the model was called twice.

### Conversation state disappears after a restart

This is not a Langfuse problem. The graph currently uses `InMemorySaver`, so checkpoint state exists only in the running Python process. Langfuse retains observability records, but it is not used to restore LangGraph conversation state.

## 13. Current project maintenance notes

Current verified state:

- `langfuse>=3,<4` is declared in `pyproject.toml`; the lock file and local
  environment currently use 3.15.0.
- `pytest>=9,<10` is declared in the development dependency group; the lock
  file and local environment currently use 9.2.0.
- Scene-player graph runs use both `@observe` and `CallbackHandler`. This gives
  detailed nested records, but the hierarchy can be noisy.
- Trace metadata identifies the pseudonymous learner, conversation, adventure,
  scene, target language, configured conversation model, and model purpose.
- Creator and localizer calls are not sent through this Langfuse callback path.
  Accepted and saved authoring revisions instead retain local model and prompt
  provenance. Failed, discarded, and unsaved authoring attempts are not part of
  that local count.
- Image generation has administrator audit/error logging but no durable local
  request, token, or cost counter.
- Administrators can open **AI models and usage** from Adventure Administration
  for a plain-language explanation of this coverage and the locally stored
  accepted-authoring summary.
- `InMemorySaver` does not provide persistent conversation checkpoints across
  process restarts.

Before deployment, the trace hierarchy, prompt/output privacy, retention,
unified token and cost accounting, alerts, and incident-response ownership
still need explicit decisions.

## 14. Summary

The responsibilities can be summarized as follows:

| Component | Responsibility |
| --- | --- |
| `build_config()` | Collects execution, checkpoint, and tracing configuration |
| `thread_id` | Identifies LangGraph checkpoint state and groups Langfuse session traces |
| `graph.invoke()` | Executes the graph and emits callback events |
| `CallbackHandler` | Converts LangChain/LangGraph events into Langfuse observations |
| Metadata | Adds searchable business context to traces |
| `@observe` | Adds explicit observations around selected Python functions |
| `langfuse.flush()` | Sends buffered trace events promptly |
| Langfuse | Stores and displays traces; it does not run the application |

The central idea is simple: **LangGraph performs the work, while `CallbackHandler` watches that work and reports it to Langfuse.**

## Further reading

- [Langfuse integration for LangChain and LangGraph](https://langfuse.com/integrations/frameworks/langchain)
- [Langfuse metadata documentation](https://langfuse.com/docs/observability/features/metadata)
- [Langfuse observability data model](https://langfuse.com/docs/observability/data-model)
