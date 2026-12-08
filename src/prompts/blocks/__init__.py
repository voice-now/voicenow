"""Prompt building blocks, one module per block family.

Each block owns the text it emits (an ``en``/``id`` table next to the builder)
and a narrow responsibility:

``address``   register + tone text and the closing-variant picker
``persona``   persona/staff identity and voice-aligned agent names
``speech``    speak rules, situations, numbers, language, voice guidance
``examples``  dialog style examples (legacy and S2S)
``tools``     compact tool schema for the S2S session
``capture``   request/capture rules and the follow-up switch
"""
