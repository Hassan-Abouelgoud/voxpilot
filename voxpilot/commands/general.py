"""Conversation, assistant control and a bit of fun."""

from __future__ import annotations

import datetime as dt
import random

from voxpilot import __app_name__
from voxpilot.commands.base import Context, Registry

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my computer I needed a break, and it said: no problem, I'll go to sleep.",
    "Why did the developer go broke? Because he used up all his cache.",
    "There are 10 kinds of people in the world: those who understand binary and those who don't.",
    "Why do Java developers wear glasses? Because they don't C sharp.",
    "A SQL query walks into a bar, walks up to two tables and asks: can I join you?",
    "Why was the computer cold? It left its Windows open.",
    "How many programmers does it take to change a light bulb? None. That's a hardware problem.",
    "I would tell you a UDP joke, but you might not get it.",
    "Debugging is like being the detective in a crime movie where you are also the murderer.",
    "Why did the Linux user break up with Windows? Too many updates in the relationship.",
    "My code doesn't have bugs. It just develops random features.",
]


def _part_of_day() -> str:
    hour = dt.datetime.now().hour
    if hour < 12:
        return "morning"
    if hour < 18:
        return "afternoon"
    return "evening"


def greet(ctx: Context) -> str:  # noqa: ARG001
    return random.choice([
        f"Good {_part_of_day()}! How can I help?",
        "Hello! What can I do for you?",
        "Hi there! I'm listening.",
    ])


def how_are_you(ctx: Context) -> str:  # noqa: ARG001
    return random.choice([
        "I'm doing great, thanks for asking! How can I help?",
        "All systems running smoothly. What can I do for you?",
        "Fantastic, and ready to help!",
    ])


def who_are_you(ctx: Context) -> str:
    return (f"I'm {ctx.config.name}, your voice assistant, powered by {__app_name__}. "
            "I run offline on your computer. Say 'what can you do' to hear some ideas.")


def thanks(ctx: Context) -> str:  # noqa: ARG001
    return random.choice(["You're welcome!", "Any time!", "Happy to help!", "My pleasure."])


def joke(ctx: Context) -> str:  # noqa: ARG001
    return random.choice(JOKES)


def flip_coin(ctx: Context) -> str:  # noqa: ARG001
    return f"It's {random.choice(['heads', 'tails'])}."


def roll_dice(ctx: Context) -> str:  # noqa: ARG001
    return f"You rolled a {random.randint(1, 6)}."


def help_command(ctx: Context) -> str:
    name = ctx.config.name
    return (
        f"Say {name}, followed by a command. For example: {name}, open Firefox. "
        f"{name}, what time is it. {name}, set a timer for five minutes. "
        f"{name}, volume up. {name}, search for Python tutorials. "
        f"{name}, take a note. Or {name}, take a screenshot. "
        "You'll find the full list in the terminal, or by running voxpilot commands."
    )


def rename(ctx: Context, name: str) -> str:
    new_name = " ".join(w.capitalize() for w in name.split())[:30].strip()
    if not new_name or len(new_name) < 2:
        return "That name is too short."
    if len(new_name.split()) > 2:
        return "Please pick a name with one or two words."
    if not ctx.confirm(f"Do you want me to answer to {new_name} from now on?"):
        return "Okay, I'll keep my name."
    try:
        ctx.config.persist("assistant", "name", new_name)
        ctx.config.persist("assistant", "wake_aliases", [])
    except OSError as exc:
        return f"I couldn't save my new name: {exc}."
    rebuild = getattr(ctx, "rebuild_wake_word", None)
    if callable(rebuild):
        rebuild()
    return (f"Done! From now on, call me {new_name}. "
            "For best results, run voxpilot train-wake so I learn how you say it.")


def repeat(ctx: Context) -> str:
    return ctx.last_reply or "I haven't said anything yet."


def cancel(ctx: Context) -> str:  # noqa: ARG001
    return random.choice(["Okay.", "Never mind then.", "Alright."])


def stop_assistant(ctx: Context) -> str:
    ctx.request_exit()
    return "Goodbye! Run VoxPilot again whenever you need me."


def register(reg: Registry) -> None:
    reg.add("cancel", [
        r"(?:cancel|never ?mind|nothing|no|nope|forget (?:it|about it)|no thanks|ignore (?:that|me))",
    ], "Cancel", [], "Assistant")(cancel)
    reg.add("stop_assistant", [
        r"(?:goodbye|bye|good bye|exit|quit)(?: (?:voxpilot|assistant|now))?",
        r"(?:stop|quit|exit|close|shut ?down|turn off) (?:voxpilot|(?:the )?assistant|yourself|listening)",
        r"go to sleep",
    ], "Stop VoxPilot", ["goodbye", "stop listening"], "Assistant")(stop_assistant)
    reg.add("help", [
        r"(?:what can you do|help(?: me)?|what (?:commands|things) (?:do you (?:know|understand)|can i say)"
        r"|list (?:your |all )?commands|show (?:me )?(?:the )?commands)",
    ], "What can you do?", ["what can you do"], "Assistant")(help_command)
    reg.add("rename", [
        r"(?:change|set) your name to (?P<name>[a-z ]+)",
        r"(?:from now on )?(?:i will |i want to |let me )?call you (?P<name2>[a-z ]+)",
        r"your (?:new )?name is (?:now )?(?P<name3>[a-z ]+)",
    ], "Rename the assistant", ["change your name to Jarvis"], "Assistant")(rename)
    reg.add("repeat", [
        r"(?:repeat(?: that| it)?|say (?:that|it) again|what did you (?:just )?say|come again)",
    ], "Repeat the last answer", ["repeat that"], "Assistant")(repeat)
    reg.add("who_are_you", [
        r"(?:who|what) are you|what is your name|introduce yourself|who am i talking to",
    ], "About the assistant", ["who are you"], "Assistant")(who_are_you)
    reg.add("greet", [
        r"(?:hi|hello|hey|hiya|howdy|yo|good (?:morning|afternoon|evening)|salam|assalamu alaikum)"
        r"(?: there)?",
    ], "Greeting", [], "Fun")(greet)
    reg.add("how_are_you", [
        r"how are you(?: doing)?(?: today)?|how is it going|whats up|how do you do",
    ], "Small talk", [], "Fun")(how_are_you)
    reg.add("thanks", [
        r"(?:thank you|thanks|thank you so much|thanks a lot|cheers|good job|well done|nice)",
    ], "Thanks", [], "Fun")(thanks)
    reg.add("joke", [
        r"(?:tell me |say |give me )?(?:a |another |one more )?(?:funny )?joke|make me laugh",
    ], "Tell a joke", ["tell me a joke"], "Fun")(joke)
    reg.add("coin", [r"(?:flip|toss) a coin|heads or tails"], "Flip a coin", ["flip a coin"],
            "Fun")(flip_coin)
    reg.add("dice", [r"roll (?:a |the )?(?:die|dice)"], "Roll a die", ["roll a dice"], "Fun")(roll_dice)
