"""Lakshya's own message wording, word for word. Do not edit without his OK."""
from __future__ import annotations

CALENDLY = "https://calendly.com/aman-trypigeon/30min"

# --- opener (Nov 17, Lakshya's wording; Lakshya's account says "I'm a 19 year old founder building Pigeon" since Nov 25)
OPENER_Q = "Would you be open to me putting this list together for free?"
OPENER = ("Hey {first}\n\n"
          "Came across {brand_intro} and really liked how you're {specific}. Curious, how are you currently getting your products in front of new customers?\n\n"
          "{intro}, an AI agent that helps D2C brands acquire customers through Reddit. It finds people actively asking for product recommendations, "
          "discussing problems your product solves, or looking for alternatives. It helps you reach them through personalised DMs and get your brand "
          "discovered through relevant posts and comments.\n\n"
          "I'd love to send you 10 real Reddit threads where people could be potential customers for {brand}, along with suggestions on how to engage with them. {q}")
OPENER_INTRO = {"Lakshya": "I'm a 19-year-old founder building Pigeon", "Thea": "I'm on the team building Pigeon"}
MARK_OPENER = "potential customers for"


def opener(account: str, first: str, brand: str, specific: str) -> str:
    b = (brand or "").strip()
    return OPENER.format(first=first, brand_intro=b or "what you're building", specific=specific.strip().rstrip("."),
                         intro=OPENER_INTRO[account], brand=b or "you", q=bold(OPENER_Q))


# ===== Chat flow (Lakshya's doc, Dec 2 2026). {my} is "my" from Lakshya's account, "our" from Thea's.

# --- they agree to a call
CALLBOOK = ("Sounds good. Here's Aman's calendar: {link}\n\n"
            "He's {my} cofounder and will walk you through how we'd approach this for {brand}. Feel free to pick whatever time works for you.")
# --- they suggest a call time
CALLBOOK_PROPOSED = ("Yep, {time} works.\n\n"
                     "Aman, {my} cofounder, will join the call. Could you book it here so it's on both our calendars?\n\n{link}")

# --- call reminder (sent the day before the call)
REMINDER = "Hey {first}, just a quick reminder about our call tomorrow.\n\nLooking forward to speaking with you."

# --- 1. they show interest in the list (the list starts building at the same moment)
QUAL1 = ("Hey {first}, happy to put this together.\n\n"
         "Before I start, just wanted to understand a little more about {brand}. Are you already using Reddit to get customers, "
         "or is it something you haven't really explored yet?")
# --- 2. after they answer about Reddit
QUAL2 = "Got it. And where do most of your customers currently come from? Paid ads, influencers, organic social, or something else?"
# --- 3. after they answer about channels
QUAL3 = ("And what's been the bigger challenge lately? Finding new customers consistently, getting better returns from your existing channels, "
         "or simply getting more people to discover {brand}?")
PLAIN_YES = QUAL1  # old name kept for the cloud tasks / older code paths

# --- 4. sending the list (the file goes with it)
LIST = ("Hey {first}, I've put together the list for {brand}.\n\n"
        "I've picked out 10 Reddit conversations where people are discussing things related to what you sell. "
        "Thought these would be a good starting point to show you the kind of opportunities we're finding.\n\n"
        "Have a look whenever you get a chance. Would love to know what you think.")

# --- no-reply sequence (Nov 17), FU1..FU5, two days apart
FU = [
    ("Hey {first}, just following up!\n\n"
     "There are already people on Reddit asking for recommendations and looking for products in {brand_s} category. "
     "Most brands simply aren't part of those conversations, which means they're missing potential customers who are already interested in buying.\n\n"
     "That's exactly what we're helping brands tap into with Pigeon. Would love to show you a few examples for {brand}!"),
    ("Something worth considering: people on Reddit often share exactly what they're looking for, what they're struggling with and which products they're comparing.\n\n"
     "Instead of spending more on ads to find potential customers, {brand} could engage with people who are already showing interest in products like yours.\n\n"
     "Pigeon helps identify these conversations and reach those people through personalised outreach."),
    ("There's also a brand visibility opportunity on Reddit.\n\n"
     "When people ask for product recommendations or discuss problems your product solves, {brand} can become part of those relevant conversations through useful posts and comments.\n\n"
     "This helps potential customers discover your brand while they're actively researching products in your category."),
    ("Hey {first}, here's what I'd love to put together for {brand}:\n\n"
     "• 10 Reddit threads where people are actively looking for products like yours.\n"
     "• The specific customer needs and problems being discussed.\n"
     "• Suggestions for how {brand} could engage with each conversation.\n\n"
     "This would give you a practical look at potential customers and marketing opportunities you might currently be missing on Reddit. Happy to do it for free!"),
    ("Hey {first}, I'll make this my last follow-up!\n\n"
     "I genuinely think Reddit could be an interesting channel for {brand} to find potential customers and build visibility beyond paid ads.\n\n"
     "If you'd like me to put together those 10 relevant Reddit opportunities, just let me know. Otherwise, no worries at all!\n\n"
     "And if you'd prefer not to receive any more messages from me, just let me know and I won't follow up again."),
]

# Markers used to recognise our own templated messages in a thread (dedupe across this agent and the cloud tasks)
# Each marker is a tuple: the current wording first, then older wordings still sitting in threads.
MARK_CALLBOOK = ("calendly.com/aman-trypigeon",)
MARK_REMINDER = ("quick reminder about our call", "remind you about our call at")
MARK_PLAIN_YES = ("just wanted to understand a little more about", "Happy to put this together for you")
MARK_QUAL1 = ("Are you already using Reddit to get customers", "Are you currently using Reddit to acquire customers")
MARK_QUAL2 = ("where do most of your customers currently come from",)
MARK_QUAL3 = ("what's been the bigger challenge lately",)
MARK_LIST = ("I've put together the list for", "here's the list of Reddit conversations we found")


def my(account: str) -> str:
    return "my" if account == "Lakshya" else "our"


def brand_forms(brand: str | None) -> dict:
    """{brand}, {brand_s} (possessive). 'you'/'your' when the brand isn't clear (Lakshya's rule)."""
    b = (brand or "").strip()
    if not b:
        return {"brand": "you", "brand_s": "your"}
    return {"brand": b, "brand_s": b + ("'" if b.endswith("s") else "'s")}


def fill(tpl: str, first: str, brand: str | None = None, **kw) -> str:
    d = brand_forms(brand)
    d.update(first=first, **kw)
    return tpl.format(**d)


def fu_text(step: int, first: str, brand: str | None) -> str:
    """step is 1..5"""
    return fill(FU[step - 1], first, brand)


def bold(s: str) -> str:
    """Unicode sans-serif bold (used for the opener's last question)."""
    o = []
    for ch in s:
        c = ord(ch)
        if 65 <= c <= 90:
            o.append(chr(0x1D5D4 + c - 65))
        elif 97 <= c <= 122:
            o.append(chr(0x1D5EE + c - 97))
        elif 48 <= c <= 57:
            o.append(chr(0x1D7EC + c - 48))
        else:
            o.append(ch)
    return "".join(o)
