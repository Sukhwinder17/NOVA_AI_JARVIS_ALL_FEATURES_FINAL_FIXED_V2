from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta

from .action_loader import discover_actions
from .plugin_loader import discover_plugins
from .llm_router import LLMRouter
from .task_state import TaskManager
from .task_planner import TaskPlanner
from .intent_router import classify_intent, command_text
from . import config
from memory.memory_manager import load_memory, format_memory_for_prompt
from memory.conversation_history import load_history, append_message


class NovaOrchestrator:
    def __init__(self, ui=None):
        self.ui = ui
        self.registry = discover_actions(config.BASE_DIR / "actions", logger=self._log)
        try:
            self.plugins = discover_plugins(
                config.BASE_DIR / "plugins",
                core_tool_names=self.registry.names(),
                logger=self._log,
            )
        except Exception:
            self.plugins = None
        self.router = LLMRouter(self.registry)
        self.task_manager = TaskManager()
        self.planner = TaskPlanner(self)
        self.history = load_history(40)
        self._last_provider = ""
        self._lock = threading.Lock()
        self._last_files = False
        self._pending_sms_schedule = None

    def set_attachment(self, file_path: str):
        self.task_manager.set_attachment(file_path)

    def _log(self, msg):
        print("[NOVA]", msg)
        if self.ui and hasattr(self.ui, "write_log"):
            self.ui.write_log(msg)

    def _run(self, name, args):
        ctx = {
            "player": self.ui,
            "speak": getattr(self.ui, "speak_text", None),
            "response": None,
            "session_memory": load_memory(),
            "task_manager": self.task_manager,
        }

        # Critical-action recovery: WhatsApp sending must remain callable even
        # if startup discovery skipped its module. Load the exact bundled file
        # lazily and report the real import/validation error instead of the
        # misleading generic "Action is not available" message.
        if name == "send_message" and not self.registry.has(name):
            try:
                import importlib.util
                action_path = config.BASE_DIR / "actions" / "send_message.py"
                spec = importlib.util.spec_from_file_location(
                    "_nova_send_message_recovery", action_path
                )
                if spec is None or spec.loader is None:
                    raise ImportError(f"Cannot load action file: {action_path}")
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                tool = getattr(module, "TOOL", None)
                if not isinstance(tool, dict) or tool.get("name") != "send_message":
                    raise ValueError("send_message.py does not expose the expected TOOL declaration")
                handler = tool.get("handler")
                if not callable(handler):
                    raise ValueError("send_message TOOL handler is not callable")
                self._log("Recovered send_message action through lazy loading.")
                return handler(parameters=args, **{
                    key: value for key, value in ctx.items()
                    if key in __import__("inspect").signature(handler).parameters
                    or any(p.kind == p.VAR_KEYWORD for p in __import__("inspect").signature(handler).parameters.values())
                })
            except Exception as exc:
                self._log(f"send_message lazy-load failed: {type(exc).__name__}: {exc}")
                return f"WhatsApp action could not load: {type(exc).__name__}: {exc}"

        return self.registry.run(name, args, ctx)

    @staticmethod
    def _extract_file_search_query(text: str) -> str:
        """Return only the target filename/topic, never the full spoken command."""
        raw = str(text or "").strip().strip("\\\"'")
        # Explicit filename forms have priority: everything after "file name"
        # or "filename" is the user's search term.
        m = re.search(
            r"\b(?:file\s+name|filename)\s*(?:is|:|called|named)?\s+(.+)$",
            raw, re.I,
        )
        if m:
            query = m.group(1).strip().strip("\\\"'")
            query = re.sub(r"\s+(?:please|thanks|thank you)$", "", query, flags=re.I)
            return query.strip()

        # Natural phrasing: "find my tennis file", "search for tennis files",
        # "find files named tennisv.py", "can you please find the file tennisv.py".
        patterns = [
            r"\b(?:files?|documents?|folders?)\s+(?:named|called|matching|containing)\s+(.+)$",
            r"\b(?:find|search(?:\s+for)?|locate|look\s+for|show\s+me)\s+(?:me\s+)?(?:the\s+)?(?:file|files|document|documents|folder|folders)\s+(.+)$",
            r"\bmy\s+(.+?)\s+files?\s*$",
            r"\b(?:find|search(?:\s+for)?|locate|look\s+for|show\s+me)\s+(?:my\s+)?(.+?)\s+files?\s*$",
            r"\b(?:find|search(?:\s+for)?|locate|look\s+for|show\s+me)\s+(?:my\s+)?(.+?)\s+(?:file|document|folder)\s*$",
        ]
        for pattern in patterns:
            m = re.search(pattern, raw, re.I)
            if m:
                query = m.group(1).strip().strip("\\\"'")
                query = re.sub(r"^(?:named|called|for)\s+", "", query, flags=re.I)
                query = re.sub(r"\s+(?:please|thanks|thank you)$", "", query, flags=re.I)
                return query.strip()

        # Last-resort cleanup for broader natural-language requests.
        return NovaOrchestrator._clean_search_query(raw)

    @staticmethod
    def _clean_search_query(text: str) -> str:
        q = re.sub(
            r"\b(?:can you please|could you please|can you|could you|please|find|search|locate|look for|show me|search for|look up|google|web|internet|network)\b",
            " ", text, flags=re.I,
        )
        q = re.sub(
            r"\b(?:file\s+name|filename|files?|file|my|the|all|on my|in my|laptop|computer|pc|"
            r"document|documents|folder|folders|related to|related|named|name|online|on the web|please)\b",
            " ", q, flags=re.I,
        )
        return re.sub(r"\s+", " ", q).strip()

    def _direct(self, text: str):
        t = text.strip()
        low = t.lower()

        from .system_controls import dispatch
        system_reply = dispatch(t)
        if system_reply is not None:
            return system_reply

        # Keep an SMS schedule draft alive until the user explicitly supplies
        # an SMS body. Unrelated conversation must NOT consume the draft.
        if self._pending_sms_schedule:
            if re.fullmatch(r"(?:cancel|nevermind|never mind|stop)s*", low):
                self._pending_sms_schedule = None
                return "Scheduled SMS cancelled."

            # Explicit message handoff: "message: hello", "send message: hello",
            # or "the message is hello".
            body_match = re.match(
                r"^(?:send\s+)?(?:the\s+)?message\s*(?:is|:)s*(.+)$",
                t, re.I | re.S,
            )
            if body_match:
                pending = self._pending_sms_schedule
                self._pending_sms_schedule = None
                return self._run("smsgate_sms", {
                    "action": "schedule",
                    "recipient": pending["recipient"],
                    "message": body_match.group(1).strip(" \"'"),
                    "send_at": datetime.fromtimestamp(
                        pending["trigger_at_ms"] / 1000
                    ).astimezone().isoformat(),
                })

            # A clear SMS command can also provide the pending body.
            if re.match(r"^(?:send|sms|text)\s+(?:this\s+)?(?:message\s+)?(?:saying|say|that\s+says)\b", low):
                pending = self._pending_sms_schedule
                body = re.sub(
                    r"^(?:send|sms|text)\s+(?:this\s+)?(?:message\s+)?(?:saying|say|that\s+says)\s*",
                    "",
                    t, flags=re.I,
                ).strip(" \"'")
                if body:
                    self._pending_sms_schedule = None
                    return self._run("smsgate_sms", {
                        "action": "schedule",
                        "recipient": pending["recipient"],
                        "message": body,
                        "send_at": datetime.fromtimestamp(
                            pending["trigger_at_ms"] / 1000
                        ).astimezone().isoformat(),
                    })



        # Voice controls
        if low in ("listen", "start listening", "listen now"):
            return "__LISTEN__"
        if low in ("stop listening", "stop listen", "stop hearing"):
            return "__STOP_LISTEN__"
        if low in ("stop speaking", "be quiet", "shut up"):
            return "__STOP_SPEAKING__"

        # Diagnostics / feature health check
        if re.fullmatch(r"(?:check|test|diagnose|scan)\s+(?:nova\s+)?(?:features?|systems?|capabilities?)", low):
            return self._run("feature_diagnostics", {})

        # Email search commands. Handle these before the LLM/task planner so
        # phrases like "search my email for internship" execute against Gmail.
        if re.search(r"\b(?:search|find|look for|look up)\b", low) and re.search(r"\b(?:email|emails|inbox|mail)\b", low):
            qmatch = re.search(
                r"\b(?:search|find|look for|look up)\s+(?:my|the)?\s*(?:email|emails|inbox|mail)\s+(?:for|about|regarding|on)\s+(.+)$",
                t, re.I,
            )
            if not qmatch:
                qmatch = re.search(
                    r"\b(?:search|find|look for|look up)\s+(?:my|the)?\s*(?:email|emails|inbox|mail)\s+(.+)$",
                    t, re.I,
                )
            query = qmatch.group(1).strip() if qmatch else ""
            if query:
                return self._run("email_manager", {
                    "action": "search",
                    "query": query,
                    "limit": 25,
                })
            return "Tell me what to search for in your email."

        # Android phone bridge commands.
        phone = r"\b(?:phone|android|mobile)\b"
        if re.search(r"\b(?:connect|pair|link)\b", low) and re.search(phone, low):
            address_match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3}:\d+)", t)
            return self._run("phone_manager", {"action": "connect", "address": address_match.group(1) if address_match else ""})

        if re.search(phone, low) and re.search(r"\b(?:status|battery|charge|charging)\b", low):
            return self._run("phone_manager", {"action": "status"})

        if re.search(phone, low) and re.search(r"\b(?:info|information|details|model|android version)\b", low):
            return self._run("phone_manager", {"action": "info"})

        # Scheduled SMS commands. The schedule is stored on the phone, so the
        # laptop/ADB connection is needed only while creating it.
        # A two-step form is also supported:
        #   "send SMS to 123... at 7:30 PM"
        #   NOVA: "Type your message."
        #   User: "my full message in any words"
        def _parse_scheduled_datetime(text_value: str):
            """Parse explicit dates such as '6 Oct 5 PM'."""
            now = datetime.now().astimezone()
            s = re.sub(r"\s+", " ", text_value.strip())
            m = re.search(
                r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+"
                r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
                r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
                r"nov(?:ember)?|dec(?:ember)?)(?:\s+(?P<year>20\d{2}))?\s+"
                r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)\b",
                s, re.I,
            )
            if not m:
                return None
            months = {"jan":1,"feb":2,"mar":3,"apr":4,"may":5,"jun":6,
                      "jul":7,"aug":8,"sep":9,"oct":10,"nov":11,"dec":12}
            month = months[m.group("month").lower()[:3]]
            day = int(m.group("day"))
            year = int(m.group("year") or now.year)
            hour = int(m.group("hour"))
            minute = int(m.group("minute") or 0)
            if hour < 1 or hour > 12 or minute > 59:
                raise ValueError
            if m.group("ampm").lower() == "pm" and hour != 12:
                hour += 12
            elif m.group("ampm").lower() == "am" and hour == 12:
                hour = 0
            try:
                target = now.replace(year=year, month=month, day=day,
                                    hour=hour, minute=minute, second=0, microsecond=0)
            except ValueError:
                raise ValueError
            if not m.group("year") and target <= now:
                target = target.replace(year=target.year + 1)
            if target <= now:
                raise ValueError("past_time")
            return target

        # High-priority explicit SMS scheduling syntax.
        # A numeric recipient means PHONE/SMSGate by default.
        # WhatsApp is only selected when the command explicitly contains "WhatsApp".
        explicit_sms_date = re.match(
            r"""^(?:schedule\s+|send\s+)?(?:an?\s+)?(?:sms|text(?:\s+message)?)\s+to\s+"""
            r"""(?P<recipient>\+?\d{10,13})\s+(?:at\s+|on\s+)?"""
            r"""(?P<date>\d{1,2}(?:st|nd|rd|th)?\s+"""
            r"""(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"""
            r"""jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"""
            r"""oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+20\d{2})?)\s+"""
            r"""(?:at\s+)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*"""
            r"""(?P<ampm>am|pm)\s+(?:saying|say|that\s+says|:|-)\s*"""
            r"""["']?(?P<message>.+?)["']?$""",
            t, re.I | re.S,
        )
        if explicit_sms_date:
            try:
                target = _parse_scheduled_datetime(
                    f"{explicit_sms_date.group('date')} "
                    f"{explicit_sms_date.group('hour')}:{explicit_sms_date.group('minute') or '00'} "
                    f"{explicit_sms_date.group('ampm')}"
                )
                return self._run("smsgate_sms", {
                    "action": "schedule",
                    "recipient": explicit_sms_date.group("recipient"),
                    "message": explicit_sms_date.group("message").strip(),
                    "send_at": target.isoformat(),
                })
            except ValueError as exc:
                if str(exc) == "past_time":
                    return "That date and time has already passed. Please enter a future date and time."
                return "Please use a valid date and time, for example: 6 Oct 5 PM."

        explicit_sms_date_no_body = re.match(
            r"""^(?:schedule\s+|send\s+)?(?:an?\s+)?(?:sms|text(?:\s+message)?)\s+to\s+"""
            r"""(?P<recipient>\+?\d{10,13})\s+(?:at\s+|on\s+)?"""
            r"""(?P<date>\d{1,2}(?:st|nd|rd|th)?\s+"""
            r"""(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"""
            r"""jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"""
            r"""oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+20\d{2})?)\s+"""
            r"""(?:at\s+)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*"""
            r"""(?P<ampm>am|pm)\s*$""",
            t, re.I,
        )
        if explicit_sms_date_no_body:
            try:
                target = _parse_scheduled_datetime(
                    f"{explicit_sms_date_no_body.group('date')} "
                    f"{explicit_sms_date_no_body.group('hour')}:{explicit_sms_date_no_body.group('minute') or '00'} "
                    f"{explicit_sms_date_no_body.group('ampm')}"
                )
                self._pending_sms_schedule = {
                    "recipient": explicit_sms_date_no_body.group("recipient"),
                    "trigger_at_ms": int(target.timestamp() * 1000),
                }
                return f"Sure. Type your message now. I will schedule the SMS to {explicit_sms_date_no_body.group('recipient')} for {target.strftime('%d %b %Y, %I:%M %p')}."
            except ValueError as exc:
                if str(exc) == "past_time":
                    return "That date and time has already passed. Please enter a future date and time."
                return "Please use a valid date and time, for example: 6 Oct 5 PM."

        no_body_patterns = [
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?:at\s+|on\s+)?(?P<date>\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+20\d{2})?)\s+(?:at\s+)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?$""",
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?:(?P<day>tomorrow)\s+)?at\s+(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?$""",
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+at\s+(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)$""",
        ]

        def _scheduled_target(match):
            if match.groupdict().get("date"):
                return _parse_scheduled_datetime(
                    f"{match.group('date')} {match.group('hour')}:{match.group('minute') or '00'} {match.group('ampm') or ''}"
                )
            hour = int(match.group("hour"))
            minute = int(match.group("minute") or 0)
            ampm = (match.group("ampm") or "").lower()

            if ampm:
                if hour < 1 or hour > 12 or minute > 59:
                    raise ValueError
                if ampm == "pm" and hour != 12:
                    hour += 12
                elif ampm == "am" and hour == 12:
                    hour = 0
            elif hour > 23 or minute > 59:
                raise ValueError

            now = datetime.now().astimezone()
            target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if match.groupdict().get("day") == "tomorrow":
                target += timedelta(days=1)
            elif target <= now:
                raise ValueError("past_time")

            return target

        for pattern in no_body_patterns:
            m = re.match(pattern, t, re.I)
            if m:
                try:
                    target = _scheduled_target(m)
                    self._pending_sms_schedule = {
                        "recipient": m.group("recipient").strip(),
                        "trigger_at_ms": int(target.timestamp() * 1000),
                    }
                    when = target.strftime("%d %b %Y, %I:%M %p")
                    return (
                        f"Sure. Type your message now. I will schedule the SMS to "
                        f"{m.group('recipient').strip()} for {when}."
                    )
                except ValueError as exc:
                    if str(exc) == "past_time":
                        return "That time has already passed. Please enter a future time, such as 3:10 PM, or say 'tomorrow at 2:10 PM'."
                    return "Please give me a valid time, such as 7:30 PM."

        scheduled_sms_patterns = [
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?P<date>\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+20\d{2})?)\s+(?:at\s+)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?\s+(?:saying|say|that\s+says|:)\s*["']?(?P<message>.+?)["']?$""",
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?:(?P<day>tomorrow)\s+)?at\s+(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?\s+(?:saying|say|that\s+says|:)\s*["']?(?P<message>.+?)["']?$""",
            r"""^(?:schedule\s+(?:an?\s+)?(?:sms|text(?:\s+message)?)|send\s+(?:an?\s+)?(?:sms|text(?:\s+message)?))\s+at\s+(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?\s+to\s+(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?:saying|say|that\s+says|:)\s*["']?(?P<message>.+?)["']?$""",
        ]
        for pattern in scheduled_sms_patterns:
            m = re.match(pattern, t, re.I)
            if m:
                try:
                    target = _scheduled_target(m)
                    return self._run("smsgate_sms", {
                        "action": "schedule",
                        "recipient": m.group("recipient").strip(),
                        "message": m.group("message").strip(),
                        "send_at": target.isoformat(),
                    })
                except ValueError as exc:
                    if str(exc) == "past_time":
                        return "That time has already passed. Please enter a future time, such as 3:10 PM, or say 'tomorrow at 2:10 PM'."
                    return "Please give me a valid time, such as 7:30 PM."

        # Explicit WhatsApp commands. Mentioning "WhatsApp" is required
        # when sending to a phone number through WhatsApp.
        whatsapp_number = re.match(
            r"""^(?:whatsapp\s+)?(?:send\s+)?(?:a\s+)?(?:whatsapp\s+)?(?:message\s+)?"""
            r"""(?:to\s+)?(?P<recipient>\+?\d{10,13})\s+(?:saying|say|that\s+says|:|-)\s*"""
            r"""["']?(?P<message>.+?)["']?$""",
            t, re.I | re.S,
        )
        if whatsapp_number and re.search(r"\bwhatsapp\b", low):
            return self._run("send_message", {
                "receiver": whatsapp_number.group("recipient"),
                "message_text": whatsapp_number.group("message").strip(),
                "platform": "whatsapp",
            })

        # Native SMS commands. These open the phone's real SMS composer with the
        # recipient and message filled in, instead of creating a NOVA notification.
        sms_patterns = [
            r"""^(?:send\s+(?:an?\s+)?sms|send\s+(?:a\s+)?text(?:\s+message)?|sms)\s+(?:to\s+)?(?P<recipient>\+?\d[\d\s().-]{4,}?)\s+(?:saying|say|that\s+says|:|-)\s*["']?(?P<message>.+?)["']?$""",
        ]
        for pattern in sms_patterns:
            m = re.match(pattern, t, re.I)
            if m:
                return self._run("smsgate_sms", {
                    "action": "send",
                    "recipient": m.group("recipient").strip(),
                    "message": m.group("message").strip(),
                })

        if re.search(r"\b(?:send|show)\b", low) and re.search(r"\bnotification\b", low) and re.search(phone, low):
            msg = re.sub(r"^.*?\bnotification\b\s*(?:to\s+(?:my\s+)?phone)?\s*(?:saying|that says|message)?\s*", "", t, flags=re.I).strip(" :")
            return self._run("phone_manager", {"action": "notify", "message": msg or "NOVA AI notification"})

        if re.search(phone, low) and re.search(r"\bscreenshot\b", low):
            return self._run("phone_manager", {"action": "screenshot"})

        if re.search(phone, low) and re.search(r"\b(?:notification|notifications|messages|sms|texts?)\b", low) and re.search(r"\b(?:read|show|check|see|latest|recent|new)\b", low):
            return self._run("phone_notifications", {"limit": 20})

        if re.search(phone, low) and re.search(r"\b(?:clipboard|clip board)\b", low):
            if re.search(r"\b(?:read|show|get|what(?:'s| is)?)\b", low):
                return self._run("phone_manager", {"action": "clipboard_get"})
            m = re.search(r"(?:copy|put|set)\s+(?:this|text)?\s*(?:to|on|in)\s+(?:my\s+)?phone(?:'s)?\s+clipboard\s*[:,-]?\s*(.+)$", t, re.I)
            if not m:
                m = re.search(r"(?:copy|put)\s+(.+?)\s+(?:to|on)\s+(?:my\s+)?phone(?:'s)?\s+clipboard$", t, re.I)
            if m:
                return self._run("phone_manager", {"action": "clipboard_set", "text": m.group(1).strip()})
            return "Tell me what you want copied to your phone clipboard."

        if re.search(phone, low) and re.search(r"\b(?:volume|sound)\b", low):
            if re.search(r"\b(?:up|increase|louder)\b", low):
                direction = "up"
            elif re.search(r"\b(?:down|decrease|lower|quieter)\b", low):
                direction = "down"
            elif re.search(r"\b(?:mute|silent)\b", low):
                direction = "mute"
            else:
                return "Say volume up, volume down, or mute on my phone."
            return self._run("phone_manager", {"action": "volume", "direction": direction})

        if re.search(phone, low) and re.search(r"\b(?:play|pause|next|previous|prev)\b", low):
            if re.search(r"\bnext\b", low):
                media_action = "next"
            elif re.search(r"\b(?:previous|prev)\b", low):
                media_action = "previous"
            elif re.search(r"\bpause\b", low):
                media_action = "pause"
            else:
                media_action = "play"
            return self._run("phone_manager", {"action": "media", "media_action": media_action})

        if re.search(phone, low) and re.search(r"\b(?:open|launch|start)\b", low) and not re.search(r"https?://", low):
            m = re.search(r"\b(?:open|launch|start)\s+(.+?)(?:\s+on\s+(?:my\s+)?phone)?$", t, re.I)
            if m:
                app = m.group(1).strip()
                if app.lower() not in ("phone", "mobile", "android"):
                    return self._run("phone_manager", {"action": "launch_app", "app": app})

        if re.search(phone, low) and re.search(r"\b(?:open|go to|visit)\b", low) and re.search(r"https?://|\b(?:www\.|youtube|google|instagram|facebook|whatsapp|spotify)\b", low):
            url = re.search(r"https?://\S+", t)
            if url:
                target = url.group(0)
            else:
                targets = {
                    "youtube": "https://www.youtube.com/",
                    "google": "https://www.google.com/",
                    "instagram": "https://www.instagram.com/",
                    "facebook": "https://www.facebook.com/",
                    "whatsapp": "https://web.whatsapp.com/",
                    "spotify": "https://open.spotify.com/",
                }
                target = next((u for k, u in targets.items() if k in low), "")
            if target:
                return self._run("phone_manager", {"action": "open_url", "url": target})

        if re.search(r"\b(?:disconnect|unlink)\b", low) and re.search(phone, low):
            return self._run("phone_manager", {"action": "disconnect"})

        # Email intelligence commands.
        if re.search(r"\b(?:check|show|scan|read|summarize|review)\b", low) and re.search(r"\b(?:email|emails|inbox|mail)\b", low):
            if re.search(r"\b(?:important|urgent|assignment|work)\b", low):
                return self._run("email_manager", {"action": "important"})
            if re.search(r"\b(?:deadline|deadlines|due)\b", low):
                return self._run("email_manager", {"action": "deadlines"})
            return self._run("email_manager", {"action": "summary", "limit": 30})

        if re.search(r"\b(?:connect|link|add)\b", low) and re.search(r"\b(?:email|gmail|outlook|yahoo|mail)\b", low):
            return self._run("email_manager", {"action": "connect"})

        if re.fullmatch(r"(?:email|mail)\s+(?:accounts?|connected)", low):
            return self._run("email_manager", {"action": "accounts"})

        # Direct file/folder listing commands must route to file_controller,
        # not fall through to the LLM planner (which may silently do nothing).
        if re.search(r"\b(?:list|show|display|view)\b", low) and re.search(
            r"\b(?:downloads?|documents?|desktop|files? on my desktop|files? in my downloads|files? in my documents)\b",
            low,
        ):
            if re.search(r"\bdownloads?\b", low):
                folder = "downloads"
            elif re.search(r"\bdocuments?\b", low):
                folder = "documents"
            else:
                folder = "desktop"
            return self._run("file_controller", {"action": "list", "path": folder})

        # WhatsApp commands are deterministic local actions. Route them
        # before the LLM planner so a missing tool declaration cannot prevent
        # the command from reaching the bundled send_message handler.
        whatsapp_patterns = [
            r"^send\s+(?:a\s+)?whatsapp\s+message\s+to\s+(.+?)\s+saying\s+(.+)$",
            r"^send\s+whatsapp\s+to\s+(.+?)\s+(?:saying|say)\s+(.+)$",
            r"^whatsapp\s+(?:message\s+)?to\s+(.+?)\s+(?:saying|say)\s+(.+)$",
        ]
        for pattern in whatsapp_patterns:
            match = re.match(pattern, t, re.I | re.S)
            if match:
                receiver = match.group(1).strip(" \"'")
                message_text = match.group(2).strip(" \"'")
                if receiver and message_text:
                    return self._run("send_message", {
                        "receiver": receiver,
                        "message_text": message_text,
                        "platform": "whatsapp",
                    })

        # Natural Language Task Planning & Orchestration layer
        # Handle PC file searches before the task planner.
        if re.search(r"\b(?:find|search|locate|look for|show me)\b", low) and re.search(r"\b(?:file|files|pdf|project|document|folder|python|code|dataset|image|video|filename|file\s+name)\b", low):
            q = self._extract_file_search_query(t)
            if not q:
                q = t
            result = self._run("everything_file_finder", {"action": "search", "query": q, "limit": 500})
            self._last_files = True
            return result

        planned = self.planner.handle_natural_input(t)
        if planned is not None:
            return planned[0]

        # WhatsApp message commands MUST be handled before generic open-app routing.
        patterns = [
            r"^open\s+whatsapp(?:\s+web)?\s+and\s+(?:say|send(?:\s+message)?)\s+(.+?)\s+to\s+(.+?)$",
            r"^whatsapp\s+(?:say|send(?:\s+message)?)\s+(.+?)\s+to\s+(.+?)$",
        ]
        for pattern in patterns:
            m = re.match(pattern, t, re.I)
            if m:
                message_text = m.group(1).strip(" \"'")
                receiver = m.group(2).strip(" \"'")
                return self._run("send_message", {
                    "receiver": receiver,
                    "message_text": message_text,
                    "platform": "whatsapp",
                })

        # "send message to NAME say MESSAGE"
        m = re.match(
            r"^(?:send\s+(?:a\s+)?message\s+to|message\s+)"
            r"(.+?)\s+(?:saying|say|that\s+says|:)\s*"
            r"[\"']?(.+?)[\"']?$", t, re.I,
        )
        if m:
            return self._run("send_message", {
                "receiver": m.group(1).strip(" \"'"),
                "message_text": m.group(2).strip(" \"'"),
                "platform": "whatsapp",
            })

        # "send MESSAGE to NAME" is WhatsApp only when the receiver is a name,
        # never a numeric phone number. Numeric recipients default to SMS above.
        m = re.match(r"^send\s+(.+?)\s+to\s+(.+?)$", t, re.I)
        if m and len(m.group(1)) < 300:
            receiver = m.group(2).strip()
            if not re.fullmatch(r"\+?\d[\d\s().-]{4,}", receiver):
                return self._run("send_message", {
                    "receiver": receiver,
                    "message_text": m.group(1).strip(),
                    "platform": "whatsapp",
                })

        # Explicit websites
        if re.fullmatch(r"(?:open|go to|start|launch)\s+(?:youtube|yt)", low):
            return self._run("browser_control", {
                "action": "go_to", "browser": "chrome", "url": "https://www.youtube.com/"
            })

        if re.fullmatch(r"(?:open|go to|start|launch)\s+whatsapp(?:\s+web)?", low):
            return self._run("browser_control", {
                "action": "go_to", "browser": "chrome", "url": config.WHATSAPP_URL
            })

        if re.fullmatch(r"(?:open|go to|start|launch)\s+datalens", low):
            return self._run("open_datalens", {})

        # Explicit web/network search. This avoids making the LLM merely explain
        # how to search the internet.
        if re.search(r"\b(?:search|look up|find)\b", low) and re.search(
            r"\b(?:web|internet|online|network|google|latest|news)\b", low
        ):
            q = self._clean_search_query(t)
            return self._run("web_search", {"query": q or t, "mode": "search"})

        # Generic application launch. Keep this BEFORE file-result opening.
        m = re.match(
            r"^(?:open|launch|start|run|go to)\s+(.+?)"
            r"(?:\s+in\s+(?:my|the)\s+(?:laptop|computer|pc|system))?$",
            t, re.I,
        )
        if m:
            app_name = m.group(1).strip()
            if app_name and not app_name.isdigit():
                return self._run("open_app", {"app_name": app_name})

        # Whole-PC Everything search.
        if re.search(r"\b(?:find|search|locate|look for|show me)\b", low) and re.search(
            r"\b(?:file|files|pdf|project|document|folder|python|code|dataset|image|video|filename|file\s+name)\b",
            low,
        ):
            # For natural commands like "find my gradient descent files",
            # Everything must receive only the filename phrase between "my" and "files".
            q = self._extract_file_search_query(t)
            if not q:
                q = t
            result = self._run("everything_file_finder", {
                "action": "search", "query": q, "limit": 500
            })
            self._last_files = True
            return result

        # Open a previous Everything result by number/name.
        m = re.match(r"^open\s+(\d+|.+)$", t, re.I)
        if m:
            ref = m.group(1).strip()
            # Open directly from NOVA's stored search results first. This avoids
            # relying on Everything's internal module cache between messages.
            resolved = self.task_manager.resolve_file_ref(ref)
            if resolved:
                try:
                    import os
                    os.startfile(resolved)
                    return f"Opened: {resolved}"
                except Exception as exc:
                    return f"Could not open {resolved}: {exc}"
            if ref.isdigit() or self._last_files:
                return self._run("everything_file_finder", {
                    "action": "open", "ref": ref
                })

        return None

    def handle(self, text: str, provider: str | None = None):
        text = str(text or "").strip()
        if not text:
            return "", "local"

        mode = classify_intent(text, pending=bool(self.task_manager.get_task() or self.task_manager.pending_confirmation or self._pending_sms_schedule), attachment=bool(self.task_manager.last_attachment))
        self._log('Intent: ' + mode)
        # Explicit vision questions already return a complete answer from the
        # vision model; avoid a redundant second text-model tool round.
        direct = None
        request = command_text(text)
        if mode == 'mixed' and re.match(r"^(?:explain|describe|analy[sz]e|inspect|what can you see|what is (?:visible|on)|what do you see|read)", request, re.I) and not re.search(r"\b(?:and then|then|and)\s+(?:save|send|email|open|launch|run|create|write|export|upload|download|attach|put|copy|install)\b", request, re.I):
            if re.search(r"\b(?:my|the|this|through|on)\s+(?:(?:my|the|current|laptop)\s+)?(?:webcam|camera)\b", request, re.I):
                direct = self._run("camera_vision", {"question": text})
            elif re.search(r"\b(?:my|the|this)\s+(?:(?:current|laptop)\s+)?(?:screen|display)\b", request, re.I):
                direct = self._run("screen_vision", {"question": text})
        if direct is None and mode in ('action', 'continuation'):
            direct = self._direct(request)
        if direct is not None:
            if direct == "__LISTEN__":
                reply, used = "Listening.", "local"
            elif direct == "__STOP_LISTEN__":
                reply, used = "Stopped listening.", "local"
            elif direct == "__STOP_SPEAKING__":
                reply, used = "Stopped speaking.", "local"
            else:
                reply, used = str(direct), "local"
            self.history.extend([
                {"role": "user", "content": text},
                {"role": "assistant", "content": reply},
            ])
            self.history = self.history[-40:]
            append_message("user", text)
            append_message("assistant", reply)
            return reply, used

        memory = load_memory()
        reply, used = self.router.run(
            text,
            self.history,
            {"memory": format_memory_for_prompt(memory), "intent": mode, "player": self.ui, "task_manager": self.task_manager, "session_memory": memory},
            provider,
        )
        self._last_provider = used
        self.history.extend([
            {"role": "user", "content": text},
            {"role": "assistant", "content": reply},
        ])
        self.history = self.history[-40:]
        append_message("user", text)
        append_message("assistant", reply)
        return reply, used
