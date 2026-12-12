"""Aid Atlas: a county-level FEMA aid analyst agent.

Pure logic (parsing, data access, analysis, formatting, conversation memory) lives in
plain Python modules so it can be tested offline. The Fetch.ai uAgents wrapper is in
``aid_atlas.agent`` and is the only module that imports ``uagents``.
"""

__version__ = "0.1.0"
