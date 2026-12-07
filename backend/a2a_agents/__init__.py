"""Sir Jee's agents, each its own A2A server with its own agent card.

    research   (A2A_RESEARCH_URL, :8101)  finds the facts a lesson will teach
    lesson     (A2A_LESSON_URL,   :8102)  writes the whiteboard lesson and its quiz;
                                          asks `research` for facts, hands the
                                          finished lesson to `narration`
    narration  (A2A_NARRATION_URL,:8103)  records the tutor's voice for each step

The website asks the lesson agent for every new lesson. Each hop falls back to
doing the work in-process when the agent it calls is not reachable.

Run all three:   python -m backend.a2a_agents all
Run one:         python -m backend.a2a_agents research
"""

import os

# The SDK's legacy per-call tracing is deprecated and unused here (Sir Jee traces
# with Langfuse). Off before any a2a module loads; an explicit setting still wins.
os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")
