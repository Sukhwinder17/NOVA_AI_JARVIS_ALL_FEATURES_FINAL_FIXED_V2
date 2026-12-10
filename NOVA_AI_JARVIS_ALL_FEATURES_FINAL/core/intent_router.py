"""Intent boundary before keyword-based local actions. No network or side effects."""
import re

_POLITE = re.compile(r"^(?:(?:hey\s+)?nova[,:\s]+|please\s+|(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+)?|(?:i\s+(?:want|need)\s+(?:you|u)\s+to)\s+)+", re.I)
_QUESTION = re.compile(r"^(?:what(?:'s| is| are| does| do| can| should| was| were| happens)?|why|how|when|where|who|which|is|are|does|do|did|should|would|could|can|will)\b", re.I)
_EXPLAIN = re.compile(r"^(?:explain|define|describe|differentiate|distinguish|solve|answer|calculate|evaluate|derive|prove|summari[sz]e|translate|teach|discuss|elaborate|compare|rewrite|draft|outline|interpret|help me (?:understand|solve|answer|study|prepare)|tell me (?:about|why|how|what)|give me (?:an? |the )?(?:answer|explanation|definition|examples?|notes|solution|summary|difference|formula)|show me (?:an? )?examples?)\b", re.I)
_ACTION = re.compile(r"^(?:open|launch|start|run|execute|close|quit|connect|pair|link|unlink|disconnect|send|schedule|sms|whatsapp|message|text|attach|find|search|locate|look up|look for|visit|go to|click|tap|press|scroll|type|copy|paste|set|adjust|increase|decrease|raise|lower|turn|enable|disable|toggle|mute|unmute|volume|brightness|lock|unlock|shut down|shutdown|restart|reboot|minimi[sz]e|maximi[sz]e|install|uninstall|update|download|upload|delete|remove|move|rename|create|save|edit|build|play|pause|stop|listen|remember|forget|recall|check|test|diagnose|scan|monitor|undo|revert|cancel|abort|read|show|list|display|view|take|organize|organise|notify)\b", re.I)
_RESOURCE = re.compile(r"^(?:(?:i\s+(?:want|would like|need)\s+to\s+learn)|(?:how\s+to\s+(?:learn|start learning))|(?:guide\s+(?:for|to))|(?:(?:(?:give|show|find|recommend|suggest|list)\s+(?:me\s+)?|best\s+|top\s+|good\s+)*(?:(?:learning\s+)?resources?|roadmaps?|tutorials?|courses?|(?:youtube\s+)?channels?)(?:\s+(?:for|to learn|on|about))?))\s+.+", re.I)
_LOCAL_READ = re.compile(r"^(?:(?:what(?:'s| is| are)|how much)\s+(?:my|the current)\s+(?:phone|mobile|android|laptop|computer|pc|battery|cpu|ram|gpu|disk|volume|brightness|clipboard)|what (?:do you|does nova) remember|what (?:were|are) we doing|what was the task|what's the task|what is the current task)\b", re.I)
_LIVE_CONTEXT = re.compile(r"^(?:explain|describe|analy[sz]e|read|inspect|look at|what (?:is|can you see))\s+(?:this|my|the current|the|what is on)\s+(?:screen|display|camera|webcam|clipboard|uploaded file|attached file|attachment)\b", re.I)
_MIXED = re.compile(r"\b(?:and then|then|and)\s+(?:please\s+)?(?:save|send|email|open|launch|run|create|write|export|upload|download|attach|put|copy|install)\b", re.I)
_FOLLOWUP = re.compile(r"^(?:yes|no|confirm|send it|do it|sure|proceed|yep|ok|okay|yeah|send now|cancel|abort|stop task|never mind|don't send|nope|continue|ready|done|signed in|logged in|status|current task|what were we doing\??|what are we doing\??|what was the task\??|what's the task\??|(?:open\s+|file\s+|result\s+|#\s*)?\d+)$", re.I)
_INFO_SEARCH = re.compile(r"^(?:find|search(?:\s+for)?|look up|show me)\s+(?:an?\s+|the\s+)?(?:answer|definition|explanation|solution|example|difference|formula)\b", re.I)
_CODE_DRAFT = re.compile(r"^(?:write|generate|give me|create)\s+(?:an?\s+|some\s+|the\s+)?(?:\w+\s+){0,3}(?:code|program|function|script|query|algorithm|snippet|example|paragraph|essay|email|message|letter|report|poem)\b", re.I)
_DISK_TARGET = re.compile(r"\b(?:save|into (?:a|the) file|in (?:a|the) file|to (?:a|the|my) file|on my (?:pc|computer|laptop|desktop)|in (?:vs code|vscode|notepad)|(?:and|then)\s+(?:run|execute|send|open|build))\b", re.I)

def command_text(text):
    return _POLITE.sub("", text.strip()).strip()

def is_resource_request(text):
    t = command_text(text)
    return bool(_RESOURCE.match(t)) and "\n" not in t

def classify_intent(text, pending=False, attachment=False):
    """Return answer, action, mixed, continuation or general.
    General conversation may use read-only public information tools, never local actions.
    """
    raw = str(text or "").strip()
    t = command_text(raw)
    low = t.lower()
    if not t:
        return "general"
    if _FOLLOWUP.fullmatch(t):
        return "continuation"
    if re.match(r"^(?:do not|don't|dont|never|without)\b", low):
        return "answer"
    if attachment and re.match(r"^(?:analy[sz]e|summari[sz]e|explain|read|extract|convert|solve|answer)\b", low) and re.search(r"\b(?:this|attached|uploaded|file|pdf|document|spreadsheet|image)\b", low):
        return "mixed"
    if _LIVE_CONTEXT.match(t) or re.match(r"^(?:what can you see|what is on (?:my|the) screen)\b", low):
        return "mixed"
    if _LOCAL_READ.match(t):
        return "action"
    if is_resource_request(t):
        return "action"
    # Pasted questions and exam sheets are content, not desktop instructions.
    first = re.sub(r"^(?:[-*#]\s*|\d+[.)]\s*|q(?:uestion)?\s*\d*[:.)]\s*)+", "", t, flags=re.I)
    question_lines = sum(bool(_QUESTION.match(re.sub(r"^(?:[-*#]\s*|\d+[.)]\s*)+", "", line.strip())) or _EXPLAIN.match(re.sub(r"^(?:[-*#]\s*|\d+[.)]\s*)+", "", line.strip()))) for line in t.splitlines() if line.strip())
    if "\n" in t and (question_lines >= 2 or t.count("?") >= 2):
        return "answer"
    if _QUESTION.match(first) or _EXPLAIN.match(first) or _INFO_SEARCH.match(first) or _CODE_DRAFT.match(first):
        if not _QUESTION.match(first) and _MIXED.search(first):
            return "mixed"
        if _CODE_DRAFT.match(first) and _DISK_TARGET.search(first):
            return "mixed"
        return "answer"
    if re.match(r"^(?:i (?:want|need|would like) to|help me)\s+", low):
        inner = re.sub(r"^(?:i (?:want|need|would like) to|help me)\s+", "", t, flags=re.I)
        if _ACTION.match(inner):
            return "mixed"
        return "answer"
    # Bare greetings, topic names, and free-form questions stay conversational.
    if _ACTION.match(t):
        if _MIXED.search(t) or "\n" in t:
            return "mixed"
        if re.match(r"^(?:find|search|show|list|give)\b", low) and re.search(r"\b(?:time complexity|algorithm|formula|difference|advantages|disadvantages|examples?|definitions?)\b", low) and not re.search(r"\b(?:my|local|files?|folder|desktop|downloads|documents)\b", low):
            return "answer"
        return "action"
    if pending and not _QUESTION.match(first) and len(t) <= 200 and "\n" not in t:
        return "continuation"
    return "general"
