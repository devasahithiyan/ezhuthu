"""Round 47, item 2: a Tamil "yes, submit" is accepted for the finish question, and only there."""
import pytest

from app.scribe_core import confirm_reply


def reply(text, action="finish"):
    return confirm_reply(text, action)["reply"]


@pytest.mark.parametrize("said", [
    "ஆமாம், சப்மிட் பண்ணுங்க.", "ஆமா submit பண்ணுங்க", "ஓகே சப்மிட்.", "ஆமாம் மேடம்.",
    "ஆமாம் சப்மிட் பண்ணுங்க மேடம்", "சப்மிட் பண்ணுங்க", "சப்மிட்.", "சப்மிட் பண்ணிடுங்க.",
    "சமர்ப்பிக்கவும்.", "ஆமாம்",
])
def test_yes(said):
    assert reply(said) == "yes"


@pytest.mark.parametrize("said", [
    "சப்மிட்டா?", "சப்மிட் பண்ணட்டுமா?", "சப்மிட் பண்ணலாமா?", "ஆமா சப்மிட்டா?",
    "ஆமாம் சப்மிட் பண்ணுங்க இன்னும் ஒரு வாக்கியம் இருக்கு", "ஆமா, அடுத்த கேள்வி",
])
def test_unclear(said):
    assert reply(said) == "unclear"


@pytest.mark.parametrize("said", ["சப்மிட் பண்ணாதீங்க", "ஆமா ஆனா சப்மிட் பண்ணாதீங்க", "இல்ல சப்மிட் பண்ண வேண்டாம்"])
def test_no(said):
    assert reply(said) == "no"


@pytest.mark.parametrize("action", ["delete", "maybeCommand"])
def test_other_actions_unchanged(action):
    assert reply("சப்மிட் பண்ணுங்க", action) == "move"
